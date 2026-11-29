"""Helmi bot (Telegram Bot API): tells a user a card is waiting while Helmi is closed.

Write-only to the user's own chat with the bot; it never touches other chats. One bot serves
every user (F25): the chat of a user is the private chat from the first ``/start`` of THEIR
Telegram account (``users.tg_user_id``), and a ``/start`` from an unknown account makes a pending
user and sends a one-time link to the phone page, where Telegram is connected. Message texts are
never logged or stored. The token sits in the URL, so the httpx request log is silenced.
"""

import asyncio
import logging
import math
import re
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import httpx

from nod import bot_cards as bc
from nod.gateway import Decision
from nod.live import LiveIngest
from nod.phone import public_base
from nod.phrases import t
from nod.recipes import bot_text, card_about, recipes_of, set_bot_name
from nod.schemas import Card, GmailSend, TgSendMessage
from nod.settings import Settings
from nod.users import UserRow, Users

if TYPE_CHECKING:
    from nod.gateway import Hub

log = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines carry the bot token

_START = re.compile(r"/start(@\w+)?(\s.*)?", re.DOTALL)  # not /startfoo
_AGENT_LINK = re.compile(r"agent_([\w-]{4,40})")  # F24 deep link payload: /start agent_<code>


class BoundBot:
    """The bot as one user sees it (the notifier's ``Outbox``): only that user's chat."""

    def __init__(self, bot: "Bot", user_id: str) -> None:
        self._bot, self.user_id = bot, user_id

    async def chat_id(self) -> int | None:
        u = await self._bot.users.get(self.user_id)
        return None if u is None else u.bot_chat_id

    async def send(self, text: str) -> int | None:
        if (chat := await self.chat_id()) is None:
            return None
        return await self._bot.send_to(chat, text)

    async def edit(self, message_id: int, text: str) -> bool:
        if (chat := await self.chat_id()) is None:
            return False
        return await self._bot.edit_in(chat, message_id, text)


def _stored_secret(db_path: Path) -> str:
    """The callback key kept next to the DB file; made on first use (":memory:" = not kept)."""
    if str(db_path) == ":memory:":
        return secrets.token_hex(32)
    f = db_path.with_name("bot_callback.key")
    try:
        if key := f.read_text().strip():
            return key
    except OSError:
        pass
    key = secrets.token_hex(32)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(key)
        f.chmod(0o600)
    except OSError as e:
        log.warning("bot callback key not saved: %s", type(e).__name__)
    return key


class Bot:
    def __init__(
        self,
        users: Users,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.users = users
        self.settings = settings
        token = settings.telegram_bot_token.get_secret_value()
        self.enabled = bool(token)
        self.secret = settings.bot_callback_secret.get_secret_value() or (
            _stored_secret(settings.db_path) if self.enabled else ""
        )
        self._file_base = f"https://api.telegram.org/file/bot{token}/"
        self._sleep = sleep
        # F26-3: chat -> (user, card, message with the old buttons), set by "Edit".
        # ponytail: in memory, a restart forgets it (the user presses Edit again)
        self._waiting: dict[int, tuple[str, str, int | None]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        # F27: (user_id, card_id) -> stop reading that card's chat; set by the app to
        # Hub.stop_reading (app.py). Unset (tests) -> the button says "not yet".
        self.on_stop: Callable[[str, str], Awaitable[bool]] | None = None
        self._http = httpx.AsyncClient(
            base_url=f"https://api.telegram.org/bot{token}/",
            timeout=settings.bot_timeout_seconds,
            transport=transport,
        )
        self._offset = 0
        if not self.enabled:
            log.warning("no TELEGRAM_BOT_TOKEN: Helmi bot notifications are off")

    def for_user(self, user_id: str) -> BoundBot:
        return BoundBot(self, user_id)

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._http.aclose()

    async def settle(self) -> None:
        """Wait for countdowns in progress (tests)."""
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _call(
        self,
        method: str,
        body: dict[str, Any],
        wait_s: float | None = None,
        retry: bool = True,
    ) -> Any:
        """Bot API call; one retry on failure (NF-1), then None. Only codes are logged."""
        for attempt in range(2 if retry else 1):
            try:
                kw: dict[str, Any] = {} if wait_s is None else {"timeout": wait_s}
                r = await self._http.post(method, json=body, **kw)
                if r.status_code == 200 and (data := r.json()).get("ok"):
                    return data["result"]
                err = str(r.status_code)
            except (httpx.HTTPError, ValueError) as e:
                err = type(e).__name__
            log.warning("bot %s failed (try %d): %s", method, attempt + 1, err)
        return None

    async def send_to(self, chat_id: int, text: str) -> int | None:
        """Send to one chat; returns the message id, None if not possible."""
        if not self.enabled:
            return None
        res = await self._call("sendMessage", {"chat_id": chat_id, "text": text})
        return int(res["message_id"]) if res else None

    async def edit_in(self, chat_id: int, message_id: int, text: str) -> bool:
        if not self.enabled:
            return False
        body = {"chat_id": chat_id, "message_id": message_id, "text": text}
        return await self._call("editMessageText", body) is not None

    async def poll_once(self) -> None:
        """One long-poll of getUpdates; ``/start`` binds the sender's private chat to their user."""
        wait = self.settings.bot_poll_seconds
        updates: list[dict[str, Any]] | None = await self._call(
            "getUpdates",
            {
                "offset": self._offset,
                "timeout": wait,
                "allowed_updates": ["message", "callback_query"],
            },
            wait_s=wait + self.settings.bot_timeout_seconds,
            retry=False,
        )
        for u in updates or []:
            self._offset = max(self._offset, int(u["update_id"]) + 1)
            try:  # one broken update must not stop the polling; only the error type is logged
                if "callback_query" in u:
                    await self._callback(u)
                else:
                    await self._message(u.get("message") or {})
            except Exception as e:
                log.error("bot update failed: %s", type(e).__name__)

    async def _message(self, m: dict[str, Any]) -> None:
        chat: dict[str, Any] = m.get("chat") or {}
        sender = _sender(m)
        # only the sender's own private chat: in a group the bot would write to strangers
        if chat.get("type") != "private" or chat.get("id") != sender or sender is None:
            return
        if start := _START.fullmatch(str(m.get("text", ""))):
            await self._start(int(sender), int(chat["id"]))
            if link := _AGENT_LINK.fullmatch((start[2] or "").strip()):
                await self._recipe_card(int(sender), int(chat["id"]), link[1])
        else:
            await self._reply(int(sender), int(chat["id"]), m)

    async def _start(self, tg_user_id: int, chat_id: int) -> None:
        lang = self.settings.ui_lang
        if (known := await self.users.by_tg_user(tg_user_id)) is not None:
            await self.users.set_bot_chat(known.id, chat_id)
            log.info("bot: chat of user %s saved", known.id)
            if known.pending:  # still has to sign in with Telegram: a fresh link
                await self._link(chat_id, known.id, lang)
            else:
                await self.send_to(chat_id, t(lang, "bot_known"))
            return
        cap = self.settings.new_users_per_day
        if cap > 0 and await self.users.new_today() >= cap:  # T14: no new account past the cap
            log.warning("bot: daily signup limit reached")
            await self.send_to(chat_id, t(lang, "bot_full"))
            return
        uid = await self.users.create_pending(tg_user_id, chat_id)
        log.info("bot: new user %s", uid)
        await self._link(chat_id, uid, lang)

    async def username(self) -> str | None:
        """The bot's own @name (getMe), for t.me links; remembered per Users."""
        if not self.enabled:
            return None
        me: dict[str, Any] | None = await self._call("getMe", {})
        name = me.get("username") if me else None
        if isinstance(name, str) and name:
            set_bot_name(self.users, name)
            return name
        return None

    async def _recipe_card(self, tg_user_id: int, chat_id: int, code: str) -> None:
        """F24-2: the shared agent as a card with «Add to Helmi», which opens the phone page of the
        import. The button carries a one-time sign-in link, so a new user lands signed in."""
        user = await self.users.by_tg_user(tg_user_id)
        hub = await self.users.hub(user.id) if user else None
        lang = hub.settings.ui_lang if hub else self.settings.ui_lang
        p = await recipes_of(self.users).get(code)
        if p is None:
            await self.send_to(chat_id, bot_text(lang, "gone"))
            return
        text = bot_text(lang, "card", name=p.name, about=card_about(p))
        base = public_base(self.settings)
        if user is None or base is None:
            await self.send_to(chat_id, text + "\n\n" + bot_text(lang, "no_page", name=p.name))
            return
        token = await self.users.issue_link(user.id)
        url = f"{base}/m?k={token}&next=/m/import/{code}"
        button = {"text": bot_text(lang, "add"), "url": url}
        await self._call(
            "sendMessage",
            {"chat_id": chat_id, "text": text, "reply_markup": {"inline_keyboard": [[button]]}},
        )

    async def _link(self, chat_id: int, user_id: str, lang: str) -> None:
        base = public_base(self.settings)
        if base is None:
            await self.send_to(chat_id, t(lang, "bot_welcome_off"))
            return
        token = await self.users.issue_link(user_id)
        await self.send_to(chat_id, t(lang, "bot_welcome", url=f"{base}/m?k={token}"))

    # ── F26a: cards as bot messages ──────────────────────────────────────
    async def wants_duplicate(self, hub: "Hub") -> bool:
        """prefs.duplicate_to_bot of this user (default off): the card goes to the bot even
        while the glasses are open."""
        async with hub.db.execute(
            "SELECT value FROM prefs WHERE user_id=? AND key='duplicate_to_bot'", (hub.user_id,)
        ) as cur:
            row = await cur.fetchone()
        return row is not None and row["value"] == "1"

    async def push_card(self, user_id: str, card: Card, lang: bc.Lang) -> None:
        u = await self.users.get(user_id)
        if not self.enabled or u is None or u.bot_chat_id is None or u.tg_user_id is None:
            return
        await bc.send_card(self, u.bot_chat_id, card, lang, self.secret, u.tg_user_id)

    def _spawn(self, coro: Awaitable[None]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _callback(self, upd: dict[str, Any]) -> None:
        qid = bc.callback_query_id(upd)
        if qid is None:
            return
        q = cast("dict[str, Any]", upd["callback_query"])
        tg: Any = cast("dict[str, Any]", q.get("from") or {}).get("id")
        user = await self.users.by_tg_user(tg) if isinstance(tg, int) else None
        lang: bc.Lang = self.settings.ui_lang
        # a bad signature, a foreign account or a foreign card: refused, nothing is touched
        cb = (
            bc.parse_update(upd, self.secret, tg)
            if user is not None and isinstance(tg, int)
            else None
        )
        hub = await self.users.hub(user.id) if user is not None and cb is not None else None
        card = None
        if user is not None and cb is not None and hub is not None:
            lang = hub.settings.ui_lang
            card = await self._card_of(hub, user, cb.card)
        if user is None or cb is None or hub is None or card is None:
            await bc.refuse(self, qid, lang)
            return
        if user.bot_chat_id is None or cb.chat_id != user.bot_chat_id or cb.message_id is None:
            await bc.refuse(self, qid, lang)
            return
        chat, mid = user.bot_chat_id, cb.message_id
        if cb.action != "stop" and cb.version != card.version:  # INV-8: only what was shown
            await bc.answer(self, qid, bc.say(lang, "changed"), alert=True)
            await bc.clear_buttons(self, chat, mid)
            if card.status == "pending":
                assert user.tg_user_id is not None
                await bc.send_card(
                    self, chat, hub.with_lang(card), lang, self.secret, user.tg_user_id
                )
            return
        if cb.action == "stop":
            if self.on_stop is None:
                await bc.answer(self, qid, bc.say(lang, "stop_soon"), alert=True)
                return
            await bc.answer(self, qid)
            if await self.on_stop(user.id, card.id):
                await bc.clear_buttons(self, chat, mid)
            return
        if cb.action == "edit" and card.status == "pending":
            await bc.answer(self, qid)
            self._waiting[chat] = (user.id, card.id, mid)
            await bc.send_text(self, chat, bc.edit_prompt(lang))
            return
        decisions: dict[str, Decision] = {"send": "approve", "skip": "skip", "undo": "undo"}
        if cb.action in decisions:
            res = await hub.decide(card.id, decisions[cb.action], cb.version)
            if res.outcome == "applied":
                await bc.answer(self, qid)
                await self._applied(hub, user, res.card or card, cb.action, chat, mid, lang)
                return
        await bc.answer(self, qid, bc.say(lang, "stale"))
        if cb.action != "undo":  # the buttons of a handled card must not stay
            await bc.clear_buttons(self, chat, mid)

    async def _card_of(self, hub: "Hub", user: UserRow, ref: str) -> Card | None:
        """The user's card behind a callback ref; INV-10c: ``Users.authorize`` decides."""
        card_id = ref
        if ref.startswith("~"):  # a long id is carried as a hash: find it among the open cards
            card_id = next((c.id for c in await hub.queue.active() if bc.card_ref(c.id) == ref), "")
        if not card_id or not await self.users.authorize(user.id, card_id):
            return None
        return await hub.queue.get(card_id)

    async def _applied(
        self, hub: "Hub", user: UserRow, card: Card, action: str, chat: int, mid: int, lang: bc.Lang
    ) -> None:
        if action == "skip":
            await bc.clear_buttons(self, chat, mid)
        elif action == "undo":  # same cancel as on the glasses; the card is pending again
            await bc.edit_text(self, chat, mid, bc.say(lang, "undone"))
            assert user.tg_user_id is not None
            await bc.send_card(self, chat, hub.with_lang(card), lang, self.secret, user.tg_user_id)
        else:
            assert user.tg_user_id is not None
            n = math.ceil(hub.settings.undo_seconds)
            if n > 0:
                text, kb = bc.undo_message(
                    n, lang, self.secret, user.tg_user_id, card.id, card.version
                )
                await bc.edit_text(self, chat, mid, text, kb)
            self._spawn(self._countdown(hub, user.tg_user_id, card, chat, mid, n, lang))

    async def _countdown(
        self, hub: "Hub", tg: int, card: Card, chat: int, mid: int, n: int, lang: bc.Lang
    ) -> None:
        """Once a second the message shows the seconds left; at 0 the buttons go and, when the
        executor is done, the receipt comes as a separate message. The send itself is the
        hub's (queue window, executor): nothing is written to the outside from here (INV-4)."""
        while n > 0:
            await self._sleep(1)
            n -= 1
            cur = await hub.queue.get(card.id)
            if cur is None or cur.status != "approved":
                return  # undone (the undo handler already edited the message)
            if n > 0:
                text, kb = bc.undo_message(n, lang, self.secret, tg, card.id, cur.version)
                await bc.edit_text(self, chat, mid, text, kb)
        await bc.edit_text(self, chat, mid, f"{card.from_}: {card.gist}")  # no buttons
        for _ in range(self.settings.bot_receipt_wait_seconds):
            await hub.run_due()
            cur = await hub.queue.get(card.id)
            if cur is None or cur.status not in ("approved", "executing", "done"):
                if cur is not None and cur.status == "failed":
                    await bc.send_text(self, chat, bc.say(lang, "failed"))
                return
            if cur.status == "done":
                receipt = await self._receipt(hub, card.id)
                if receipt is not None:
                    await bc.send_text(
                        self, chat, bc.receipt_message(receipt, lang, hub.settings.timezone)
                    )
                return
            await self._sleep(1)

    async def _receipt(self, hub: "Hub", card_id: str) -> Any:
        async with hub.db.execute(
            "SELECT id FROM receipts WHERE user_id=? AND card_id=? ORDER BY at DESC LIMIT 1",
            (hub.user_id, card_id),
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else await hub.receipts.get(row["id"])

    # ── F26-3: edit by text or voice ─────────────────────────────────────
    async def _reply(self, tg: int, chat: int, m: dict[str, Any]) -> None:
        user = await self.users.by_tg_user(tg)
        wait = self._waiting.get(chat)
        if user is None or wait is None or wait[0] != user.id:
            return
        hub = await self.users.hub(user.id)
        if hub is None:
            return
        lang: bc.Lang = hub.settings.ui_lang
        text = m.get("text")
        if isinstance(text, str) and text.startswith("/"):
            del self._waiting[chat]  # a command ends the wait
            return
        if not isinstance(text, str):
            voice = m.get("voice")
            if not isinstance(voice, dict):
                return
            text = await self._voice_text(hub, cast("dict[str, Any]", voice))
            if not text:
                await bc.send_text(self, chat, bc.say(lang, "no_voice"))
                return  # still waiting
        del self._waiting[chat]
        new = await self._redraft(hub, wait[1], text)
        if new is None:
            await bc.send_text(self, chat, bc.say(lang, "too_long"))
            return
        if wait[2] is not None:
            await bc.clear_buttons(self, chat, wait[2])
        assert user.tg_user_id is not None
        await bc.send_card(self, chat, hub.with_lang(new), lang, self.secret, user.tg_user_id)

    async def _redraft(self, hub: "Hub", card_id: str, text: str) -> Card | None:
        """The new text as the card's reply: the same steps as a voice edit on the glasses
        (pending -> thinking -> pending with the text). None: not possible."""
        card = await hub.queue.get(card_id)
        if card is None or card.status != "pending":
            return None
        if await hub.queue.begin_edit(card_id, card.version) is None:
            return None
        actions = [
            a.model_copy(update={"text": text}) if isinstance(a, TgSendMessage | GmailSend) else a
            for a in card.actions
        ]
        try:
            new = await hub.queue.set_pending(card_id, hub.now(), preview=text, actions=actions)
            hub.drop_reply_translation(card_id)  # the draft is the user's words now (INV-8)
        except ValueError:  # over the Telegram length: the card goes back as it was
            new = await hub.queue.cancel_edit(card_id, hub.now())
            if new is not None:
                await hub.card_update(new)
            return None
        if new is not None:
            await hub.card_update(new)
        return new

    async def _voice_text(self, hub: "Hub", voice: dict[str, Any]) -> str | None:
        """Telegram voice -> text through the hub's STT. The audio stays in memory only."""
        cfg = self.settings
        ing = hub.ingest
        if not isinstance(ing, LiveIngest) or ing.stt is None:
            return None
        if (voice.get("duration") or 0) > cfg.voice_max_seconds:
            return None
        if (voice.get("file_size") or 0) > cfg.voice_max_bytes:
            return None
        info = await self._call("getFile", {"file_id": voice.get("file_id")})
        if not info or not info.get("file_path"):
            return None
        try:
            r = await self._http.get(
                self._file_base + info["file_path"], timeout=cfg.download_timeout_seconds
            )
            r.raise_for_status()
            return (
                await ing.stt.transcribe(
                    r.content, "voice.ogg", await hub.langs.stt_langs(hub.now())
                )
            ).strip() or None
        except Exception as e:  # download or STT: only the type is logged
            log.warning("bot voice failed: %s", type(e).__name__)
            return None

    async def run(self) -> None:
        await self.username()
        while self.enabled:
            await self.poll_once()
            await asyncio.sleep(1)  # keeps a failing getUpdates from spinning


def _sender(m: dict[str, Any]) -> Any:
    frm: dict[str, Any] = m.get("from") or {}
    return frm.get("id")
