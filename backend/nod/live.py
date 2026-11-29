"""Live ingest: Telegram messages and glasses voice -> cards.

With an agent runtime, messages of one chat are buffered into a series (one thought): it closes
after ``series_silence_seconds`` of quiet (typing counts as activity) or ``series_max_seconds``
after the first message, goes through triage and the Inbox agent, and becomes ONE card per chat
(a still-pending card is updated instead). Without a runtime (no Anthropic key) no card is
created and the status reports the AI as down.

Every incoming message goes through ``chat_policy.allowed`` first. Voice audio stays in memory and
is dropped after transcription. Logs carry ids, sizes and error type names only: never message
text, titles or transcripts (spec.md section 6).
"""

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, timedelta

from ulid import ULID

from nod import display
from nod.adapters.tg_client import IncomingMessage, PhotoUnavailable, RecentMessage, TgClient
from nod.agent.errands import ErrandsAgent
from nod.agent.inbox import (
    READ_CHAT_MAX,
    ChatMessage,
    InboxAgent,
    InboxInput,
    SeriesItem,
)
from nod.agent.lang import LangCtx
from nod.agent.runtime import AgentError, AgentRuntime, Draft, Image, StepHook
from nod.agent.spec import prompt_extra
from nod.agent.steps import step_hook
from nod.agent.triage import TriageResult, VoiceRoute
from nod.agents import AgentBrief
from nod.chat_policy import ChatInfo, allowed
from nod.chat_rules import ChatRules
from nod.errands import Errands
from nod.gateway import Hub
from nod.groups import (
    DigestBuffer,
    GroupMessage,
    Me,
    build_prompt,
    classify,
    digest_line,
    should_process_group,
)
from nod.handoff import HandoffBlocked
from nod.ingest import Purpose
from nod.meetings import Meetings
from nod.phrases import catch_up_gist, t
from nod.promises import Detect, Promises
from nod.schemas import (
    ITEM_LINE_MAX,
    ITEM_TITLE_MAX,
    ITEM_WITH_MAX,
    Action,
    Card,
    GmailSend,
    Item,
    TgSendMessage,
)
from nod.settings import Settings
from nod.stt import NoSpeech, Stt, SttError, pcm_rms, pcm_to_wav
from nod.style import style_samples

log = logging.getLogger(__name__)

FROM_MAX, GIST_MAX = 24, 90  # Card budgets
ERROR_MAX = 80  # card.failed error budget (v2 CP2)
Triage = Callable[[InboxInput], Awaitable[TriageResult]]
Route = Callable[[str], Awaitable[VoiceRoute]]  # spoken command: errand or plain command
Digest = Callable[[str], Awaitable[str]]  # F28: the prompt of a group digest -> its summary
VOICE_LOST = "[voice message, not transcribed]"  # the agent learns a voice came in
PHOTO_CARDS_KEEP = 50  # cards whose photo can still be looked at; the oldest are forgotten
PHOTO_MEDIA_TYPE = "image/jpeg"  # Telegram always re-encodes photos to JPEG
# Catch-up card after Resume (decision 26.11): shown on the glasses as any card, no actions.
CATCH_UP_READ_MAX = 50  # messages read per chat on a catch-up tap
CATCH_UP_FROM = "Helmi"


def _cut(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _norm(s: str) -> str:
    return s.strip().lstrip("@").lower()


class TelegramChatReader:
    """``ChatReader`` for the agent: ONE chat, only if the chat policy lets the agent read it
    (a blocklisted chat costs no request at all, as in ``style_samples``)."""

    def __init__(self, client: TgClient, settings: Settings, rules: ChatRules | None) -> None:
        # ``rules`` is required on purpose: a reader built without the F27 rules would read by the
        # old lists only (it is None only in unit tests of the reader itself)
        self._c, self._s, self._rules = client, settings, rules

    async def _readable(self, chat_id: str) -> bool:
        if _norm(chat_id) in {_norm(e) for e in self._s.chat_blocklist}:
            return False
        info = await self._c.chat_info(chat_id)
        if self._rules is not None:  # F27: the modes and folders, the same gate as live messages
            return await self._rules.permits(info, lambda: self._c.is_archived(chat_id))
        return await allowed(info, self._s, lambda: self._c.is_archived(chat_id))

    async def recent_messages(self, chat_id: str, limit: int) -> list[ChatMessage]:
        if not await self._readable(chat_id):
            return []
        got = await self._c.recent_messages(chat_id, min(limit, READ_CHAT_MAX))
        return [ChatMessage(m.sender, m.text, m.from_me, m.at) for m in got]

    async def messages_between(
        self, chat_id: str, first_id: int, last_id: int
    ) -> list[RecentMessage]:
        if not await self._readable(chat_id):
            return []
        return await self._c.messages_between(chat_id, first_id, last_id, CATCH_UP_READ_MAX)

    async def my_style(self, chat_id: str) -> list[str]:
        return await style_samples(self._c, chat_id, self._s, self._rules)


@dataclass
class _Series:
    chat_id: str
    title: str
    sender: str
    first: float
    last: float
    items: list[SeriesItem | None] = field(default_factory=lambda: list[SeriesItem | None]())
    last_msg_id: int | None = None
    first_msg_id: int | None = None  # for the pause: which ids this series covers
    busy: int = 0  # voice messages still being transcribed
    photo_msg: int | None = None  # the last photo message of the series (id only, no bytes)
    ids: list[int | None] = field(default_factory=lambda: list[int | None]())  # msg id per item
    private: bool = False  # a private chat: only there promises are looked for (F9)
    chat: ChatInfo | None = None  # re-checked at close: a chat excluded meanwhile is dropped


async def _not_archived() -> bool:
    # ponytail: archive is checked when each message arrives; not re-asked at close (API call)
    return False


@dataclass(frozen=True)
class _PhotoRef:
    """What "Look at photo" needs after the series is gone: where the photo is and what to ask
    the agent again. Kept in memory only; a restart forgets it (the action then says so)."""

    chat_id: str
    msg_id: int
    inp: InboxInput
    reply_to: int | None


class LiveIngest:
    def __init__(
        self,
        hub: Hub,
        stt: Stt | None,
        runtime: AgentRuntime | None = None,
        triage_fn: Triage | None = None,
        route_fn: Route | None = None,
        clock: Callable[[], float] = time.monotonic,
        run_loop: bool = True,
        promise_fn: Detect | None = None,
        *,
        digest_fn: Digest | None = None,
    ) -> None:
        """``clock`` is injected so tests never sleep; ``run_loop=False`` lets a test close
        series by hand with ``close_due``."""
        self.hub, self.stt = hub, stt
        self.runtime, self.triage_fn, self.route_fn = runtime, triage_fn, route_fn
        hub.ctl.route = route_fn  # a hold on the home screen is told apart by meaning (F18)
        self._errands: Errands | None = None
        self.promise_fn = promise_fn
        self._promises: Promises | None = None
        self._clock, self._run_loop = clock, run_loop
        self.digest_fn = digest_fn
        self._digest = DigestBuffer(timedelta(hours=hub.settings.group_digest_hours))
        self._group_chats: dict[str, ChatInfo] = {}  # groups with an open digest window
        self._me: Me | None = None
        self._members: dict[str, int | None] = {}  # group -> number of members, asked once
        hub.chat_stopped = self._forget_group
        self._attached: TgClient | None = None
        self._agent: InboxAgent | None = None
        self._open: dict[str, _Series] = {}
        self._closing: list[_Series] = []  # closed, still in triage / agent
        self._locks: dict[str, asyncio.Lock] = {}  # one run per chat at a time
        self._photos = OrderedDict[str, _PhotoRef]()  # card id -> its photo
        # card id -> (series, its items and message ids): what Split needs; text stays in memory
        self._parts = OrderedDict[str, tuple[_Series, list[tuple[SeriesItem, int | None]]]]()
        self._missed: dict[
            str, int
        ] = {}  # chat id -> messages that came while paused (counts only)
        self._span: dict[str, tuple[int, int]] = {}  # chat id -> lowest, highest missed msg id
        self._wake = asyncio.Event()
        self._loop_task: asyncio.Task[None] | None = None
        hub.incoming = self._incoming
        hub.has_photo = self._photos.__contains__
        hub.photo_look = self.look
        hub.parts = lambda cid: len(g[1]) if (g := self._parts.get(cid)) else 0
        hub.split_series = self.split
        hub.incoming_text = self._incoming_text
        hub.has_voice = self._has_voice
        hub.catch_up = self.catch_up
        hub.resumed = self.resumed
        hub.agent_voice = self.agent_voice
        hub.redraft = self.redraft
        hub.transcribe = self._transcribe

    async def attach(self, client: TgClient) -> None:
        """Start receiving once Telegram is connected (called by the link, no restart needed).
        Idempotent: every handler Telethon holds sees each update, so a second subscription
        after a repeated sign-in event would turn one message into two cards."""
        if self._attached is client:
            return
        self.hub.rules.folders = client.folders  # F27: folder rules need the user's folders
        client.on_message(self.on_message)
        if self.runtime is not None:
            client.on_typing(self.on_typing)
            client.on_outgoing(self.on_outgoing)  # F33: the languages the user writes in; F9
            self._agent = InboxAgent(
                self.runtime,
                TelegramChatReader(client, self.hub.settings, self.hub.rules),
                self.hub.settings,
                self.hub.now,
                self.hub.memory,
            )
            reader = TelegramChatReader(client, self.hub.settings, self.hub.rules)
            errands_agent = ErrandsAgent(
                self.runtime, reader, self.hub.ports.calendar.busy, self.hub.settings,
                self.hub.now, Errands.hint(self.hub.settings.ui_lang), self.hub.memory,
                self._standing_orders,
                self.hub.ports.calendar.upcoming,
            )  # fmt: skip
            if self.promise_fn is not None:
                self._promises = Promises(
                    self.hub, self.promise_fn, self.hub.settings,
                    lambda cid: self._locks.setdefault(cid, asyncio.Lock()),
                )  # fmt: skip
            self._errands = Errands(
                self.hub, errands_agent, client, self.hub.settings,
                lambda cid: self._locks.setdefault(cid, asyncio.Lock()), self._promises,
                Meetings(self.hub, self.hub.settings),
            )  # fmt: skip
        tick_errands = self.hub.tick

        async def tick() -> None:  # one slot in the hub: the errands tick and the group digests
            for part in (tick_errands, self.group_tick):
                if part is None:
                    continue
                try:
                    await part()
                except Exception as e:
                    log.error("tick part failed: %s", type(e).__name__)

        if self.runtime is not None:
            self.hub.tick = tick
        self._attached = client

    # ── cards ────────────────────────────────────────────────────────────
    async def _card(
        self, source: str, from_: str, gist: str, proposal: str, preview: str, actions: list[Action]
    ) -> None:
        cid = str(ULID())
        await self.hub.card_thinking(cid, _cut(from_, FROM_MAX))
        try:
            now = self.hub.now()
            card = Card.model_validate(
                {
                    "id": cid, "version": 1, "status": "pending", "created_at": now,
                    "source": source, "from": _cut(from_, FROM_MAX), "gist": _cut(gist, GIST_MAX),
                    "proposal": proposal, "preview": preview,
                    "actions": [a.model_dump() for a in actions],
                }
            )  # fmt: skip
            await self.hub.card_new(await self.hub.queue.create(card, now))
        except Exception as e:  # never leave a thinking card without an end
            log.error("card %s not created: %s", cid, type(e).__name__)
            await self.hub.card_failed(cid, t(self.hub.settings.ui_lang, "failed"))

    # ── Telegram ─────────────────────────────────────────────────────────
    def _voice_over_limit(self, m: IncomingMessage) -> bool:
        cfg = self.hub.settings
        return (m.voice_seconds or 0) > cfg.voice_max_seconds or m.voice_bytes > cfg.voice_max_bytes

    def _voice_allowed(self, m: IncomingMessage) -> bool:
        if self.stt is None:
            log.info("voice message %s skipped: STT not configured", m.msg_id)
            return False
        if self._voice_over_limit(m):
            log.info("voice message %s skipped: over the size limit", m.msg_id)
            return False  # not downloaded, no card
        return True

    async def _transcribe_voice(self, m: IncomingMessage) -> str:
        assert self.stt is not None
        async with asyncio.timeout(self.hub.settings.download_timeout_seconds):
            audio = await m.download_voice()
        langs = await self.hub.langs.stt_langs(self.hub.now())
        return await self.stt.transcribe(audio, "voice.ogg", langs)

    async def on_message(self, m: IncomingMessage) -> None:
        try:
            # F27-2 / INV-6: the cutoff. Nothing above this line: no AI, no DB row, no log. The
            # only thing a chat that passes leaves behind is its counter (numbers, F27-4).
            if not await self.hub.rules.permits(m.chat, m.is_archived) or m.service:
                return
            now = self.hub.now()
            await self.hub.rules.count(
                str(m.chat.marked_id), m.chat_title, now.date().isoformat(), now.isoformat()
            )
            if self.hub.agent == "paused":  # the AI does not see it: no series, no download, no STT
                if (
                    self.runtime is not None
                    and m.chat.kind != "group"  # a group is never read after a pause (F28-4)
                    and (m.voice_seconds is not None or m.photo or m.text.strip())
                ):
                    self._miss(str(m.chat.marked_id), 1, m.msg_id, m.msg_id)
                return
            if self.runtime is not None:
                if m.chat.kind == "group":
                    await self._group(m)
                else:
                    await self._add(m)
                return
            # No AI engine: no card at all, a template card would store the raw text (INV-5)
            log.info("message %s skipped: the AI is not connected", m.msg_id)
        except SttError as e:
            log.error("voice message %s not transcribed: %s", m.msg_id, type(e).__name__)
        except Exception as e:  # a handler error must not kill the Telethon update loop
            log.error("incoming message %s failed: %s", m.msg_id, type(e).__name__)

    # ── groups (F28) ─────────────────────────────────────────────────────
    async def _get_me(self) -> Me:
        if self._me is None:
            assert self._attached is not None
            username, names = await self._attached.my_profile()
            self._me = Me(str(await self._attached.my_id()), username, names)
        return self._me

    async def _group(self, m: IncomingMessage) -> None:
        """A message of a group that passed the cutoff: a card of its own (the user is named,
        asked, replied to or the topic of one of their agents), or a line of the next digest.
        Over the member limit (or unknown) only a chat picked by hand is read (F28-4)."""
        cfg = self.hub.settings
        chat_id = str(m.chat.marked_id)
        if m.voice_seconds is not None or not m.text.strip():
            log.info("group chat=%s message %s skipped: not text", chat_id, m.msg_id)
            return  # groups: text only
        if not self.hub.rules.explicit(m.chat):  # picked by hand: no need to count the members
            if chat_id not in self._members and m.member_count is not None:
                self._members[chat_id] = await m.member_count()  # one request per chat
            members = self._members.get(chat_id)
            # unknown number = over the limit
            if not should_process_group(
                members if members is not None else cfg.group_max_members + 1,
                False, cfg.group_max_members,
            ):  # fmt: skip
                log.info("group message %s skipped: over the member limit", m.msg_id)
                return
        gm = GroupMessage(
            chat_id, m.msg_id, m.sender_id, m.sender_name, m.text, self.hub.now(), None,
            service=m.service,
        )  # fmt: skip
        me, watch = await self._get_me(), await self.hub.book.watch_words()
        kind = classify(gm, me, watch)
        if kind == "digest" and m.reply_sender_id is not None:  # only now: a request per reply
            if (author := await m.reply_sender_id()) is not None:
                kind = classify(replace(gm, reply_to_sender_id=author), me, watch)
        log.info("group chat=%s message %s -> %s", chat_id, m.msg_id, kind)  # no text
        self._digest.add(gm, kind, m.chat_title)
        if kind == "digest":
            self._group_chats[chat_id] = m.chat
        if kind != "card":
            return
        now = self._clock()
        one = _Series(
            chat_id, m.chat_title, m.sender_name, now, now,
            [SeriesItem("text", m.text, sender=m.sender_name)], ids=[m.msg_id], chat=m.chat,
        )  # fmt: skip
        one.last_msg_id = one.first_msg_id = m.msg_id  # the reply goes to this very message
        self._closing.append(one)
        self.hub.spawn(self._process(one))
        await self.hub.push_status()

    def _forget_group(self, chat_id: str) -> None:
        self._digest.take(chat_id)
        self._group_chats.pop(chat_id, None)

    async def group_tick(self) -> None:
        """Every expiry check: the groups whose window is old enough get a summary from the cheap
        model (F28-3). Paused: nothing is touched (INV-7); a chat excluded meanwhile is dropped
        without a model call (INV-6)."""
        if self.hub.agent == "paused" or self.digest_fn is None:
            return
        lang = self.hub.settings.ui_lang
        for chat_id in self._digest.due(self.hub.now()):
            batch = self._digest.take(chat_id)
            chat = self._group_chats.pop(chat_id, None)
            if batch is None or batch.count == 0 or chat is None:
                continue  # only cards in the window: they speak for themselves
            if not await self.hub.rules.permits(chat, _not_archived):
                continue
            try:
                summary = await self.digest_fn(build_prompt(batch, lang))
            except AgentError as e:
                log.warning("group digest chat=%s failed: %s", chat_id, e.code)
                continue
            line = digest_line(batch.title, summary, batch.waiting, lang)
            now = self.hub.now()
            await self.hub.db.execute(
                "INSERT INTO group_digests (user_id, id, chat_id, period_start, summary, mentions)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    self.hub.db.uid,
                    str(ULID()),
                    chat_id,
                    now.astimezone(UTC).isoformat(),
                    summary,
                    batch.waiting,
                ),
            )
            await self.hub.db.commit()
            await self.hub.item_put(
                Item.model_validate(
                    {
                        "id": f"gd-{chat_id}",
                        "agent_id": "inbox",
                        "with": display.fit(batch.title, ITEM_WITH_MAX),
                        "state": "needs_you",
                        "title": display.fit(t(lang, "digest_title"), ITEM_TITLE_MAX),
                        "line": display.fit(line, ITEM_LINE_MAX),
                        "was": "",
                        "now": line,
                        "updated_at": now,
                    }
                )
            )
            await self.hub.group_digest(chat_id, batch.title, line, batch.waiting)

    async def on_outgoing(self, m: IncomingMessage) -> None:
        """The user's own text message: its language joins reader_langs (F33, the text is not
        kept) and, in a private chat, a promise is looked for in it (F9)."""
        try:
            if not m.service:  # also paused / voice / no text: closing a stale card is no AI work
                await self.hub.withdraw_answered(str(m.chat.marked_id))
            if self.hub.agent == "paused" or m.service or m.voice_seconds is not None:
                return
            if not m.text.strip() or not await self.hub.rules.permits(m.chat, m.is_archived):
                return
            await self.hub.langs.observe_own(m.text, self.hub.now())
            if self._promises is not None and m.chat.kind == "private":
                self.hub.spawn(
                    self._promises.observe(
                        "mine", str(m.chat.marked_id), m.chat_title, m.msg_id, m.text
                    )
                )
        except Exception as e:  # a handler error must not kill the Telethon update loop
            log.error("outgoing message %s failed: %s", m.msg_id, type(e).__name__)

    def _miss(self, chat_id: str, n: int, lo: int | None, hi: int | None) -> None:
        """Paused: remember only how many came and the id range, never the text."""
        self._missed[chat_id] = self._missed.get(chat_id, 0) + n
        if lo is not None and hi is not None:
            a, b = self._span.get(chat_id, (lo, hi))
            self._span[chat_id] = (min(a, lo), max(b, hi))

    async def on_typing(self, chat_id: str) -> None:
        """Typing or recording in a chat extends the wait of its open series (never past max)."""
        if s := self._open.get(chat_id):
            s.last = self._clock()
            self._wake.set()

    # ── series ───────────────────────────────────────────────────────────
    def _series(
        self, chat_id: str, title: str, sender: str, msg_id: int | None, private: bool = False
    ) -> _Series:
        now = self._clock()
        s = self._open.get(chat_id)
        if s is None:
            s = self._open[chat_id] = _Series(chat_id, title, sender, now, now, private=private)
        s.sender = sender  # the last writer
        s.last, s.last_msg_id = now, msg_id if msg_id is not None else s.last_msg_id
        if s.first_msg_id is None:
            s.first_msg_id = msg_id
        if self._run_loop and self._loop_task is None:  # also without Telegram (dev inject)
            self._loop_task = asyncio.create_task(self._loop())
        self._wake.set()
        return s

    async def _add(self, m: IncomingMessage) -> None:
        """One incoming message -> one series item. A photo is not downloaded: its caption and
        message id enter the series (id: for an explicit "Look at photo"). Stickers and the like
        make no item (and open no series)."""
        chat_id = str(m.chat.marked_id)
        if m.voice_seconds is not None:
            if self.stt is None:
                log.info("voice message %s skipped: STT not configured", m.msg_id)
                return
            s = self._series(
                chat_id, m.chat_title, m.sender_name, m.msg_id, m.chat.kind == "private"
            )
            s.chat = m.chat
            slot = len(s.items)
            s.items.append(None)  # keeps the order while the audio is transcribed
            s.ids.append(m.msg_id)
            s.busy += 1
            await self.hub.push_status()
            try:
                text = VOICE_LOST
                if self._voice_over_limit(m):
                    log.info("voice message %s not transcribed: over the size limit", m.msg_id)
                else:
                    try:
                        text = await self._transcribe_voice(m)
                    except Exception as e:  # STT down, timeout, download error: say so, not silence
                        log.error("voice %s not transcribed: %s", m.msg_id, type(e).__name__)
                s.items[slot] = SeriesItem("voice", text, m.voice_seconds, m.sender_name)
            finally:
                s.busy -= 1
                s.last = self._clock()
                self._wake.set()
            return
        if m.photo:
            item = SeriesItem("photo", m.text, sender=m.sender_name)
        elif m.text.strip():
            item = SeriesItem("text", m.text, sender=m.sender_name)
        else:
            return
        s = self._series(chat_id, m.chat_title, m.sender_name, m.msg_id, m.chat.kind == "private")
        s.chat = m.chat
        if m.photo:
            s.photo_msg = m.msg_id
        s.items.append(item)
        s.ids.append(m.msg_id)
        await self.hub.push_status()

    def _deadline(self, s: _Series) -> float:
        cfg = self.hub.settings
        return min(s.last + cfg.series_silence_seconds, s.first + cfg.series_max_seconds)

    def _pop_due(self) -> list[_Series]:
        now = self._clock()
        due = [s for s in self._open.values() if s.busy == 0 and now >= self._deadline(s)]
        for s in due:
            del self._open[s.chat_id]
            self._closing.append(s)
        return due

    async def close_due(self) -> None:
        """Close every series whose time is up and wait until its card (or nothing) is made."""
        due = self._pop_due()
        if due:
            await self.hub.push_status()
        await asyncio.gather(*(self._process(s) for s in due))

    async def _loop(self) -> None:
        while True:
            self._wake.clear()
            due = self._pop_due()
            if due:
                await self.hub.push_status()
            for s in due:
                self.hub.spawn(self._process(s))
            ready = [self._deadline(s) for s in self._open.values() if s.busy == 0]
            wait = max(min(ready) - self._clock(), 0) if ready else None
            try:
                await asyncio.wait_for(self._wake.wait(), wait)
            except TimeoutError:
                pass

    def _incoming(self) -> tuple[int, str | None]:
        """For the IDLE counter: how many series are being collected or worked on, and the sender
        when it is exactly one still-open series."""
        n = len(self._open) + len(self._closing)
        one = next(iter(self._open.values())) if n == 1 and self._open else None
        return n, display.from_(one.sender) if one else None

    async def _process(self, s: _Series) -> None:
        async with self._locks.setdefault(s.chat_id, asyncio.Lock()):
            try:
                await self._handle(s)
            except Exception as e:  # never kill the loop; a thinking card is ended in _handle
                log.error("series %s failed: %s", s.chat_id, type(e).__name__)
            finally:
                self._closing.remove(s)
                await self.hub.push_status()

    def _keep_photo(self, card_id: str, s: _Series, inp: InboxInput) -> None:
        """Remember the photo of the series for this card (before the card is published, so it
        carries ``has_photo``). A series without a photo keeps the card's older photo."""
        old = self._photos.get(card_id)
        msg_id = s.photo_msg if s.photo_msg is not None else old.msg_id if old else None
        if msg_id is None:
            return
        self._photos[card_id] = _PhotoRef(s.chat_id, msg_id, inp, s.last_msg_id)
        self._photos.move_to_end(card_id)
        while len(self._photos) > PHOTO_CARDS_KEEP:
            self._photos.popitem(last=False)

    async def _handle(self, s: _Series) -> None:
        items = [i for i in s.items if i is not None]
        if not items or self.runtime is None:
            return
        if self.hub.agent == "paused":  # paused while the series was open: only the count is kept
            lo, hi = s.first_msg_id, s.last_msg_id
            self._miss(s.chat_id, len(items), lo, hi)
            return
        if s.chat is not None and not await self.hub.rules.permits(s.chat, _not_archived):
            # excluded on the phone while the series was open: nothing reaches the AI (INV-6)
            log.info("series chat=%s dropped: excluded while open", s.chat_id)
            return
        if self._agent is None:  # dev inject without Telegram: nothing can read the chat
            log.info("series chat=%s dropped: no Telegram", s.chat_id)
            return
        if (
            self._promises is not None and s.private and s.last_msg_id is not None
        ):  # F9: before triage, a
            text = "\n".join(i.text for i in items if i.text and i.text != VOICE_LOST)  # "fyi" is
            if text:  # exactly what a promise looks like
                self.hub.spawn(
                    self._promises.observe("theirs", s.chat_id, s.sender, s.last_msg_id, text)
                )
        if self._errands is not None and (e := await self._errands.open_for(s.chat_id)):
            # an answer in a chat with an open errand goes to the errands agent, not to triage
            # (a bare "ok" is exactly what the errand waits for)
            await self._errands.on_reply(e, items, s.last_msg_id)
            return
        t0 = self._clock()
        log.info("series closed chat=%s items=%d in %.1f s", s.chat_id, len(items), t0 - s.first)
        briefs: list[AgentBrief] = await self.hub.book.routable(
            s.chat_id,
            s.title,
            s.private,
            await self.hub.rules.folders_of(s.chat) if s.chat is not None else frozenset(),
        )
        inbox = await self.hub.book.get("inbox")
        inbox_paused = inbox is not None and inbox.paused
        if inbox_paused and not briefs:  # the inbox is paused on the phone: nothing is called
            log.info("series chat=%s dropped: inbox paused", s.chat_id)
            return
        inp = InboxInput(s.chat_id, s.title, s.sender, items, tuple(briefs))
        target = "inbox"
        multistep = ""  # F23: the triage's own words for a task Inbox hands to Errands
        if self.triage_fn is not None:
            if self.hub.agent == "paused":  # paused while waiting: no triage call (INV-7)  # pyright: ignore[reportUnnecessaryComparison]
                self._miss(s.chat_id, len(items), s.first_msg_id, s.last_msg_id)
                return
            try:
                verdict = await self.triage_fn(inp)
                if not verdict.needs_action:
                    log.info("triage chat=%s: no action", s.chat_id)
                    await self.hub.count_hidden()
                    return
                if any(b.id == verdict.agent for b in briefs):  # an unknown id means the inbox
                    target = verdict.agent
                elif verdict.kind == "scheduling":
                    multistep = verdict.reason
            except AgentError as e:  # better to show a card than to miss one
                log.warning("triage chat=%s failed: %s, assuming action", s.chat_id, e.code)
        if self.hub.agent == "paused":  # paused during triage: no agent call (INV-7)  # pyright: ignore[reportUnnecessaryComparison]
            self._miss(s.chat_id, len(items), s.first_msg_id, s.last_msg_id)
            return
        if target != "inbox" and await self.hub.book.usable(target) is None:
            target = "inbox"  # paused or deleted while the triage ran: it is not called
        if target == "inbox" and inbox_paused:
            log.info("series chat=%s dropped: inbox paused", s.chat_id)
            return
        if (
            multistep
            and target == "inbox"
            and self._errands is not None
            and await self.hub.book.usable("errands") is not None
            and await self._errands.take(s.chat_id, s.title, multistep, items, s.last_msg_id)
        ):  # F23-1: a meeting to agree is a task for the Errands, not a one-line answer
            return
        cid = str(ULID())
        try:
            # no THINKING for an incoming series: no steps
            lang = await self._lang(inp)
            draft = await self._run_agent(target, inp, lang=lang)
            if draft is None or not draft.actions:
                log.info("agent chat=%s proposed nothing", s.chat_id)
                if target != "inbox":  # F11-5: the user's agent must not go quiet: a note
                    await self._call_user(target, s, draft.call_user if draft else "")
                return
            actions: list[Action] = [
                a.model_copy(update={"reply_to": s.last_msg_id})
                if isinstance(a, TgSendMessage)
                else a
                for a in draft.actions
            ]
            fields = {
                "gist": display.gist(draft.gist),
                "proposal": display.proposal(draft.proposal),
                "preview": draft.preview,
            }
            now = self.hub.now()
            if target != "inbox":  # a card is coming: only now is it a handoff
                await self._hand_by_scope(target, cid, s)
            card = Card.model_validate(
                {
                    "id": cid, "version": 1, "status": "pending", "created_at": now,
                    "source": "incoming", "from": display.from_(s.sender), **fields,
                    "agent_id": None if target == "inbox" else target,
                    "actions": [a.model_dump() for a in actions],
                }
            )  # fmt: skip
            created = await self.hub.queue.create(card, now)
            self.hub.card_lang(cid, lang.thread_lang, draft.translation, draft.reply_translation)
            self._remember(cid, s)
            self._keep_photo(cid, s, inp)  # before the publish, so the card carries has_photo
            await self.hub.card_new(created)
            log.info("message -> card in %.2f s", self._clock() - t0)
        except Exception as e:  # AgentError, a bad draft, a DB error: never leave thinking open
            code = e.code if isinstance(e, AgentError) else type(e).__name__
            log.error("series %s -> no card: %s", s.chat_id, code)
            self._parts.pop(cid, None)
            # the user must learn that something came in and was not read
            await self.hub.card_thinking(cid, display.from_(s.sender))
            lang = self.hub.settings.ui_lang
            msg = t(lang, "failed")
            if isinstance(e, AgentError):
                msg = t(lang, "agent_failed", code=e.code)
            await self.hub.card_failed(cid, msg[:ERROR_MAX])

    async def _hand_by_scope(self, target: str, cid: str, s: _Series) -> None:
        """F23: the triage chose a custom agent by its scope: Inbox hands the case over (the
        journal and the toast; the agent's card is made as before, nothing is asked or sent)."""
        lang = self.hub.settings.ui_lang
        who = display.fit(s.sender, ITEM_WITH_MAX)
        try:
            await self.hub.handoffs.handoff(
                Item.model_validate(
                    {
                        "id": cid, "agent_id": "inbox", "with": who, "state": "working",
                        "title": display.fit(t(lang, "call_title", n=who), ITEM_TITLE_MAX),
                        "line": "", "was": "", "now": "", "updated_at": self.hub.now(),
                    }
                ),
                target, "scope",
            )  # fmt: skip
        except HandoffBlocked as b:
            log.info("handoff to %s skipped: %s", target, b.code)

    async def _call_user(self, agent_id: str, s: _Series, reason: str) -> None:
        """A custom agent hands the case to the user (``when_to_call``, or nothing to propose):
        an item that needs the user, with the agent's one-line reason. No card, nothing to send
        (INV-1); only agent phrases are stored, never the correspondent's text (INV-5)."""
        lang = self.hub.settings.ui_lang
        who = display.fit(s.sender, ITEM_WITH_MAX)
        line = display.fit(reason, ITEM_LINE_MAX) or t(lang, "call_line")
        await self.hub.item_put(
            Item.model_validate(
                {
                    "id": str(ULID()),
                    "agent_id": agent_id,
                    "with": who,
                    "state": "needs_you",
                    "title": display.fit(t(lang, "call_title", n=who), ITEM_TITLE_MAX),
                    "line": line,
                    "was": line,
                    "now": "",
                    "updated_at": self.hub.now(),
                }
            )
        )

    async def _run_agent(
        self,
        agent_id: str,
        inp: InboxInput,
        hook: StepHook | None = None,
        images: list[Image] | None = None,
        lang: LangCtx | None = None,
    ) -> Draft | None:
        """One engine for every agent: the inbox, or a user's own agent with its instruction and
        rules in the prompt and only its allowed propose_* tools (F11-5). AgentError "paused": the
        agent was paused or deleted after it was chosen: no model call."""
        assert self._agent is not None
        a = await self.hub.book.get(agent_id)
        if (a is not None and a.paused) or (agent_id != "inbox" and (a is None or not a.enabled)):
            raise AgentError("paused")
        if agent_id != "inbox":
            assert a is not None
            return await self._agent.run(
                inp, hook, images or (), agent_id=agent_id, extra=prompt_extra(a.spec),
                actions=a.spec.allowed_actions, deny=("about",), lang=lang,
            )  # fmt: skip
        extra = prompt_extra(a.spec) if a is not None else ""  # rules the user spoke for the inbox
        return await self._agent.run(inp, hook, images or (), extra=extra, lang=lang)

    async def _lang(self, inp: InboxInput) -> LangCtx:
        """F33: who reads what and the language of this chat, decided here and told to the model."""
        texts = [i.text for i in inp.items if i.text and i.text != VOICE_LOST]
        return await self.hub.langs.ctx(inp.chat_id, texts, self.hub.now())

    async def _standing_orders(self) -> str:
        a = await self.hub.book.get("errands")
        return prompt_extra(a.spec) if a is not None else ""

    async def redraft(self, agent_id: str) -> str | None:
        """After a spoken edit (F12-1): the agent's pending card gets a new text from the new
        instruction. Same card id, ``thinking`` then ``pending`` again (INV-8: the preview is
        what will be sent). None: nothing to redraft or it did not work (the card is unchanged)."""
        if self._agent is None:
            return None
        mine = [
            c
            for c in await self.hub.queue.active()
            if c.status == "pending" and (c.agent_id or "inbox") == agent_id and c.id in self._parts
        ]
        if not mine:
            return None
        card = mine[-1]
        s, pairs = self._parts[card.id]
        inp = InboxInput(s.chat_id, s.title, s.sender, [i for i, _ in pairs])
        async with self._locks.setdefault(s.chat_id, asyncio.Lock()):
            # checked here, not before the wait for the lock: a pause or an exclusion that came
            # while another run held it must stop this one (INV-6, INV-7)
            if self.hub.agent == "paused" or (
                agent_id != "inbox" and await self.hub.book.usable(agent_id) is None
            ):
                return None
            if s.chat is not None and not await self.hub.rules.permits(s.chat, _not_archived):
                return None  # excluded since the card was made: nothing reaches the AI (INV-6)
            if (begun := await self.hub.queue.begin_edit(card.id, card.version)) is None:
                return None
            await self.hub.card_update(begun)
            try:
                hook = step_hook(self.hub.agent_step, card.id, self.hub.settings.ui_lang)
                lang = await self._lang(inp)
                draft = await self._run_agent(agent_id, inp, hook, lang=lang)
                if draft is None or not draft.actions:
                    raise AgentError("no_draft")
                actions: list[Action] = [
                    a.model_copy(update={"reply_to": s.last_msg_id})
                    if isinstance(a, TgSendMessage)
                    else a
                    for a in draft.actions
                ]
                new = await self.hub.queue.set_pending(
                    card.id, self.hub.now(), actions=actions,
                    gist=display.gist(draft.gist), proposal=display.proposal(draft.proposal),
                    preview=draft.preview,
                )  # fmt: skip
                self.hub.card_lang(
                    card.id, lang.thread_lang, draft.translation, draft.reply_translation
                )
            except BaseException as e:  # the card must never stay thinking
                if back := await self.hub.queue.cancel_edit(card.id, self.hub.now()):
                    await self.hub.card_update(back)
                if not isinstance(e, Exception):
                    raise
                log.warning("redraft %s failed: %s", card.id, type(e).__name__)
                return None
            if new is None:
                return None
            await self.hub.card_update(new)
            return card.id

    def _remember(self, card_id: str, s: _Series) -> None:
        pairs = [(i, m) for i, m in zip(s.items, s.ids, strict=True) if i is not None]
        self._parts[card_id] = (s, pairs)
        self._parts.move_to_end(card_id)
        while len(self._parts) > PHOTO_CARDS_KEEP:
            self._parts.popitem(last=False)

    def _has_voice(self, card_id: str) -> bool:
        got = self._parts.get(card_id)
        return bool(got) and any(i.kind == "voice" for i, _ in got[1])

    def _incoming_text(self, card_id: str) -> str | None:
        got = self._parts.get(card_id)
        return ("\n".join(i.text for i, _ in got[1] if i.text) or None) if got else None

    def split(self, card_id: str) -> None:
        """Split (decision 26.11): every message of the card's series becomes a series of its own
        and goes the ordinary way (triage -> agent -> card). The caller has skipped the card."""
        got = self._parts.pop(card_id, None)
        if got is None:
            return
        s, pairs = got
        now = self._clock()
        for item, msg_id in pairs:
            sender = item.sender or s.sender
            one = _Series(
                s.chat_id,
                s.title,
                sender,
                now,
                now,
                [item],
                ids=[msg_id],
                private=s.private,
                chat=s.chat,
            )
            one.last_msg_id = one.first_msg_id = msg_id
            if item.kind == "photo":
                one.photo_msg = msg_id
            self._closing.append(one)
            self.hub.spawn(self._process(one))

    # ── pause / resume (decision 26.11): paused = the AI reads nothing ───
    async def resumed(self) -> None:
        """Resume: if messages came while paused, ONE catch-up card (a pending one is updated).
        Reading happens only after the tap (``catch_up``)."""
        n = sum(self._missed.values())
        if n == 0 or self._agent is None:
            return
        lang = self.hub.settings.ui_lang
        fields = {
            "gist": catch_up_gist(lang, n),
            "proposal": t(lang, "catch_up_proposal"),
            "preview": t(lang, "catch_up_preview"),
        }
        try:
            for c in await self.hub.queue.active():
                if c.status == "pending" and c.source == "catch_up":
                    new = await self.hub.queue.update_content(c.id, actions=[], **fields)
                    if new is not None:
                        await self.hub.card_update(new)
                        return
            now = self.hub.now()
            card = Card.model_validate(
                {
                    "id": str(ULID()), "version": 1, "status": "pending", "created_at": now,
                    "source": "catch_up", "from": CATCH_UP_FROM, **fields, "actions": [],
                }
            )  # fmt: skip
            await self.hub.card_new(await self.hub.queue.create(card, now))
        except Exception as e:
            log.error("catch-up card not created: %s", type(e).__name__)

    async def catch_up(self, go: bool) -> None:
        """The decision on the catch-up card. ``go``: read the last messages of the chats that
        wrote while paused (at most the missed number each, chat policy applies) and run them as
        ordinary series. Not ``go``: forget the counts, read nothing. No write to the outside."""
        spans = self._span
        self._missed, self._span = {}, {}
        if not go or self._agent is None or self._attached is None:
            return
        reader = TelegramChatReader(self._attached, self.hub.settings, self.hub.rules)
        for chat_id in spans:  # a chat counted without ids has no range: nothing to read
            try:
                got = [
                    m
                    for m in await reader.messages_between(chat_id, *spans[chat_id])
                    if not m.from_me
                ]
                if not got:
                    continue
                title = await self._attached.title(chat_id)
                info = await self._attached.chat_info(chat_id)
                private = info.kind == "private"
            except Exception as e:
                log.error("catch-up chat=%s not read: %s", chat_id, type(e).__name__)
                continue
            now = self._clock()
            items = [SeriesItem("text", m.text, sender=m.sender) for m in got]
            s = _Series(chat_id, title, got[-1].sender, now, now, list(items), got[-1].msg_id)  # pyright: ignore[reportArgumentType]
            s.private, s.chat = private, info
            s.ids = [m.msg_id for m in got]
            self._closing.append(s)
            self.hub.spawn(self._process(s))
        await self.hub.push_status()

    async def look(self, card_id: str, version: int) -> bool:
        """ "Look at photo": the ONLY place a photo is downloaded. The card goes ``thinking``, the
        photo is fetched into memory, the agent redraws the draft with the image, the card is
        ``pending`` again (``card.update``). On any failure the card is put back unchanged and the
        error is raised. False: the card is not pending any more or changed since ``version``.
        The bytes live in this frame."""
        first = self._photos.get(card_id)
        if first is None or self._agent is None or self._attached is None:
            raise PhotoUnavailable
        async with self._locks.setdefault(first.chat_id, asyncio.Lock()):
            ref = self._photos.get(card_id)  # a series may have replaced it while we waited
            if ref is None:
                raise PhotoUnavailable
            if (card := await self.hub.queue.begin_edit(card_id, version)) is None:
                return False
            await self.hub.card_update(card)
            try:
                try:
                    async with asyncio.timeout(self.hub.settings.download_timeout_seconds):
                        data = await self._attached.download_photo(
                            ref.chat_id, ref.msg_id, self.hub.settings.photo_max_bytes
                        )
                except TimeoutError:
                    raise PhotoUnavailable from None
                if self.hub.agent == "paused":  # INV-7: no LLM call; the card goes back unchanged  # pyright: ignore[reportUnnecessaryComparison]
                    raise AgentError("paused")
                hook = step_hook(self.hub.agent_step, card_id, self.hub.settings.ui_lang)
                lang = await self._lang(ref.inp)
                draft = await self._run_agent(
                    card.agent_id or "inbox", ref.inp, hook, [Image(PHOTO_MEDIA_TYPE, data)], lang
                )
                del data
                if draft is None or not draft.actions:
                    raise AgentError("no_draft")
                actions: list[Action] = [
                    a.model_copy(update={"reply_to": ref.reply_to})
                    if isinstance(a, TgSendMessage)
                    else a
                    for a in draft.actions
                ]
                new = await self.hub.queue.set_pending(
                    card_id, self.hub.now(), actions=actions,
                    gist=display.gist(draft.gist), proposal=display.proposal(draft.proposal),
                    preview=draft.preview,
                )  # fmt: skip
                self.hub.card_lang(
                    card_id, lang.thread_lang, draft.translation, draft.reply_translation
                )
            except BaseException:  # incl. cancellation: the card must never stay thinking
                if back := await self.hub.queue.cancel_edit(card_id, self.hub.now()):
                    await self.hub.card_update(back)
                raise
            if new is not None:
                await self.hub.card_update(new)
            return True

    async def close(self) -> None:
        if (t := self._loop_task) is not None:
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)

    # ── Ingest protocol ──────────────────────────────────────────────────
    async def inject(self, chat: str, text: str | None, voice_fixture: str | None) -> None:
        """Dev only: the same flow without Telegram (a fixture name is used as text); with an
        agent the text goes through a series, triage and the agent like a real message."""
        body = text or voice_fixture or ""
        if self.runtime is None:
            return  # the AI is not connected: no card
        s = self._series(chat, chat, chat, None)
        s.items.append(SeriesItem("text", body, sender=chat))
        s.ids.append(None)
        await self.hub.push_status()

    async def command(self, text: str) -> None:
        if self._errands is not None and self.route_fn is not None and self.hub.agent != "paused":
            try:  # paused: the AI reads nothing (INV-7), the words stay a plain command card
                route = await self.route_fn(text)
            except AgentError as e:  # cannot tell: an ordinary command
                log.warning("voice routing failed: %s", e.code)
            else:
                if route.kind == "errand" and route.counterpart.strip():
                    await self._errands.start(route)
                    return
        lang = self.hub.settings.ui_lang
        gist, prop = t(lang, "command_gist") + text, t(lang, "command_proposal")
        await self._card("command", t(lang, "command_from"), gist, prop, text, [])

    async def _transcribe(self, pcm: bytes) -> str:
        if self.stt is None:
            raise SttError("STT not configured")
        rms = pcm_rms(pcm)
        log.info("voice: %d bytes rms=%.0f", len(pcm), rms)  # sizes only, never the audio
        if rms < self.hub.settings.voice_min_rms:
            raise NoSpeech("silence")  # no STT call: it would invent a phrase
        langs = await self.hub.langs.stt_langs(self.hub.now())
        text = (await self.stt.transcribe(pcm_to_wav(pcm), "voice.wav", langs)).strip()
        return text

    async def voice(self, purpose: Purpose, card_id: str | None, pcm: bytes) -> None:
        """On failure this raises: the gateway then reports ``error`` and, for an edit, puts the
        card back to pending."""
        text = await self._transcribe(pcm)
        if purpose == "command":
            await self.command(text)
            return
        if card_id is None or (card := await self.hub.queue.get(card_id)) is None:
            return
        actions = [
            a.model_copy(update={"text": text}) if isinstance(a, TgSendMessage | GmailSend) else a
            for a in card.actions
        ]
        card = await self.hub.queue.set_pending(
            card_id, self.hub.now(), preview=text, actions=actions
        )
        if card is not None:
            self.hub.drop_reply_translation(card_id)  # the draft is the user's words now (INV-8)
            await self.hub.card_update(card)

    async def agent_voice(self, item_id: str, pcm: bytes) -> None:
        """Hold inside an errand (``audio.start`` purpose agent): re-propose by the instruction."""
        if self.hub.agent == "paused":  # the AI does nothing while paused (INV-7)
            return
        text = await self._transcribe(pcm)
        if self._errands is not None and self.hub.agent != "paused":  # pyright: ignore[reportUnnecessaryComparison]
            await self._errands.reword(item_id, text)

    async def cancel_voice(self, purpose: Purpose, card_id: str | None) -> None:
        pass  # nothing is held between audio.start and audio.end
