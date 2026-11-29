"""New Gmail mail from people -> a card with a draft reply (the Telegram path, for email).

A poll lists unread Inbox mail (mailings are dropped by the adapter), then each mail goes through
triage and the Inbox agent exactly like a Telegram series, and the proposed reply becomes a
``gmail.send`` action. Nothing is sent here: the executor sends it after the user's tap (INV-1).
Mail text and addresses never reach a log line.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime

from ulid import ULID

from nod import display
from nod.adapters.ports import GmailPort, Mail, PortNotConnected
from nod.agent.inbox import ChatMessage, InboxAgent, InboxInput, SeriesItem
from nod.agent.runtime import AgentError, AgentRuntime, Draft
from nod.agent.spec import prompt_extra
from nod.agent.triage import TriageResult
from nod.gateway import Hub
from nod.phrases import t
from nod.schemas import ITEM_WITH_MAX, Action, Card, GmailSend
from nod.settings import Settings

log = logging.getLogger(__name__)

Triage = Callable[[InboxInput], Awaitable[TriageResult]]
PREFIX = "gmail:"  # chat_id of a mail thread for the agent: never a Telegram chat id
SEEN_KEEP = 300  # message ids remembered, so a mail is never handled twice
STYLE_KEEP_SECONDS = 1800.0  # the user's own mails are fetched at most this often
MAIL_SYSTEM = """

This conversation is an email thread, not a Telegram chat: the <chat> title is the subject and \
each <message> is one email (sender, plain text). Write the reply as a plain-text email: no \
subject line, a greeting and a sign-off only if the user's own mails in my_style have them. \
The line limit above is relaxed for email: up to 6 short lines unless the standing orders ask \
for more. Never promise attachments, calls or times the user did not give."""


class MailReader:
    """ChatReader for one mail thread (read only): the thread is the "chat", the user's own sent
    mail is the style."""

    def __init__(self, gmail: GmailPort, settings: Settings, clock: Callable[[], float]) -> None:
        self._g, self._s, self._clock = gmail, settings, clock
        self._style: tuple[float, list[str]] | None = None

    async def recent_messages(self, chat_id: str, limit: int) -> list[ChatMessage]:
        thread = chat_id.removeprefix(PREFIX)
        rows = await self._g.thread(thread, min(limit, self._s.gmail_thread_limit))
        return [ChatMessage(m.sender, m.text, m.from_me, m.at) for m in rows]

    async def my_style(self, chat_id: str) -> list[str]:
        now = self._clock()
        if self._style is None or now - self._style[0] > STYLE_KEEP_SECONDS:
            rows = await self._g.own_mail(self._s.gmail_thread_limit)
            self._style = (now, [m.text for m in rows if m.text])
        return self._style[1]


class GmailInbox:
    """One user's Gmail poller. State (a watermark and the handled ids) lives in ``prefs``."""

    def __init__(
        self,
        hub: Hub,
        runtime: AgentRuntime,
        triage_fn: Triage | None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.hub, self._triage = hub, triage_fn
        gmail = hub.ports.gmail
        assert gmail is not None
        self._gmail = gmail
        self._agent = InboxAgent(
            runtime, MailReader(gmail, hub.settings, clock), hub.settings, hub.now, hub.memory
        )

    # ── state ────────────────────────────────────────────────────────────
    async def _pref(self, key: str) -> str | None:
        async with self.hub.db.execute(
            "SELECT value FROM prefs WHERE user_id=? AND key=?", (self.hub.db.uid, key)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else str(row["value"])

    async def _set(self, key: str, value: str) -> None:
        await self.hub.db.execute(
            "INSERT INTO prefs (user_id, key, value) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value",
            (self.hub.db.uid, key, value),
        )
        await self.hub.db.commit()

    # ── poll ─────────────────────────────────────────────────────────────
    async def poll_once(self) -> int:
        """Cards made by this poll. The first poll only sets the watermark: an old Inbox is not
        read. A paused agent or Inbox reads nothing and keeps the watermark, so the mail that came
        meanwhile is picked up after the resume."""
        hub = self.hub
        if hub.agent == "paused" or hub.google is None or not hub.google.gmail_granted():
            return 0
        inbox = await hub.book.get("inbox")
        if inbox is not None and inbox.paused:
            return 0
        raw = await self._pref("gmail_since")
        if raw is None:
            await self._set("gmail_since", hub.now().isoformat())
            return 0
        since = datetime.fromisoformat(raw)
        try:
            mails = await self._gmail.new_mail(since, hub.settings.gmail_poll_limit)
        except PortNotConnected as e:
            log.warning("gmail poll: %s", type(e).__name__)
            return 0
        seen: list[str] = json.loads(await self._pref("gmail_seen") or "[]")
        fresh = [m for m in mails if m.id not in seen]
        if mails:  # before the work: a mail that fails is not retried every minute
            seen = [*seen, *(m.id for m in fresh)][-SEEN_KEEP:]
            top = max((m.at for m in mails if m.at), default=since)
            await self._set("gmail_seen", json.dumps(seen))
            await self._set("gmail_since", max(top, since).isoformat())
        made = 0
        for m in fresh:
            try:
                made += await self._mail(m)
            except Exception as e:  # one bad mail must not stop the others
                log.error("gmail mail not handled: %s", type(e).__name__)
        return made

    async def _mail(self, head: Mail) -> int:
        hub = self.hub
        mail = await self._gmail.read(head.id)
        who = mail.sender or mail.sender_email
        inp = InboxInput(
            PREFIX + mail.thread_id, mail.subject, who, (SeriesItem("text", mail.text),)
        )
        if self._triage is not None:
            try:
                verdict: TriageResult = await self._triage(inp)
                if not verdict.needs_action:
                    log.info("gmail triage: no action")
                    await hub.count_hidden()
                    return 0
            except AgentError as e:  # better to show a card than to miss one
                log.warning("gmail triage failed: %s, assuming action", e.code)
        lang = await hub.langs.ctx(inp.chat_id, [mail.text], hub.now())
        a = await hub.book.get("inbox")
        extra = (prompt_extra(a.spec) if a is not None else "") + MAIL_SYSTEM
        draft: Draft | None = await self._agent.run(inp, extra=extra, lang=lang)
        if draft is None or not draft.actions:
            log.info("gmail agent proposed nothing")
            return 0
        to = display.fit(who, ITEM_WITH_MAX)
        actions: list[Action] = [
            GmailSend(
                kind="gmail.send",
                message_id=mail.id,
                to_name=to,
                to_email=mail.sender_email,
                text=draft.preview,
            )
        ]
        # display.gist turns an address into «[link]»: the dots are spelled, so the user sees it
        # the domain first: a cut gist must still say where the mail came from (no spoofed tail)
        local, _, domain = mail.sender_email.rpartition("@")
        shown = f"{domain} · {local}".replace(".", " dot ")
        subject = f"{t(hub.settings.ui_lang, 'mail_tag')} {shown}: {mail.subject}"
        card = Card.model_validate(
            {
                "id": (cid := str(ULID())), "version": 1, "status": "pending",
                "created_at": (now := hub.now()), "source": "incoming",
                "from": display.from_(who),
                "gist": display.gist(f"{subject} - {draft.gist}"),
                "proposal": display.proposal(draft.proposal), "preview": draft.preview,
                "actions": [x.model_dump() for x in actions],
            }
        )  # fmt: skip
        created = await hub.queue.create(card, now)
        hub.card_lang(cid, lang.thread_lang, draft.translation, draft.reply_translation)
        await hub.card_new(created)
        log.info("mail -> card")
        return 1


async def gmail_loop(hub: Hub) -> None:
    """The poller of one user, started with the hub (live mode). Built lazily: the agent engine
    and the Gmail port must both be there; before that, nothing is read."""
    inbox: GmailInbox | None = None
    while True:
        await asyncio.sleep(hub.settings.gmail_poll_seconds)
        try:
            ingest = hub.ingest
            runtime = getattr(ingest, "runtime", None)
            if inbox is None and runtime is not None and hub.ports.gmail is not None:
                inbox = GmailInbox(hub, runtime, getattr(ingest, "triage_fn", None))
            if inbox is not None:
                await inbox.poll_once()
        except Exception as e:  # keep the loop alive
            log.error("gmail poll failed: %s", type(e).__name__)
