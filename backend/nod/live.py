"""Live ingest (phase 3): Telegram messages and glasses voice -> template cards, no agent yet.

Every incoming message goes through ``chat_policy.allowed`` first. Voice audio stays in memory and
is dropped after transcription. Logs carry ids, sizes and error type names only: never message
text, titles or transcripts (spec.md section 6).
"""

import logging
import time

from ulid import ULID

from nod.adapters.tg_client import IncomingMessage, TgClient
from nod.chat_policy import allowed
from nod.gateway import Hub
from nod.ingest import Purpose
from nod.schemas import Action, Card, TgSendMessage
from nod.stt import Stt, SttError, pcm_to_wav

log = logging.getLogger(__name__)

# Phase 3 template; the agent (phase 4) replaces it.
REPLY_PROPOSAL = "Reply: ok?"
REPLY_TEXT = "ok"
COMMAND_PROPOSAL = "Noted"
COMMAND_GIST = "You asked: "
VOICE_GIST = "Voice {m}:{s:02d}: "
FROM_MAX, GIST_MAX, PREVIEW_MAX = 24, 90, 140  # Card budgets


def _cut(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


class LiveIngest:
    def __init__(self, hub: Hub, stt: Stt | None) -> None:
        self.hub, self.stt = hub, stt
        self._attached: TgClient | None = None

    async def attach(self, client: TgClient) -> None:
        """Start receiving once Telegram is connected (called by the link, no restart needed).
        Idempotent: every handler Telethon holds sees each update, so a second subscription
        after a repeated sign-in event would turn one message into two cards."""
        if self._attached is client:
            return
        client.on_message(self.on_message)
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
                    "proposal": proposal, "preview": _cut(preview, PREVIEW_MAX),
                    "actions": [a.model_dump() for a in actions],
                }
            )  # fmt: skip
            await self.hub.card_new(await self.hub.queue.create(card, now))
        except Exception as e:  # never leave a thinking card without an end
            log.error("card %s not created: %s", cid, type(e).__name__)
            await self.hub.card_failed(cid, "Failed")

    async def _reply_card(
        self, from_: str, gist: str, chat_id: str, title: str, reply_to: int | None
    ) -> None:
        send = TgSendMessage(
            kind="tg.send_message", chat_id=chat_id, chat_title=title, text=REPLY_TEXT,
            reply_to=reply_to,
        )  # fmt: skip
        await self._card("incoming", from_, gist, REPLY_PROPOSAL, REPLY_TEXT, [send])

    # ── Telegram ─────────────────────────────────────────────────────────
    async def on_message(self, m: IncomingMessage) -> None:
        t0 = time.monotonic()
        try:
            if m.service or not await allowed(m.chat, self.hub.settings, m.is_archived):
                return
            gist = m.text
            if m.voice_seconds is not None:
                if self.stt is None:
                    log.info("voice message %s skipped: STT not configured", m.msg_id)
                    return
                cfg = self.hub.settings
                if m.voice_seconds > cfg.voice_max_seconds or m.voice_bytes > cfg.voice_max_bytes:
                    log.info("voice message %s skipped: over the size limit", m.msg_id)
                    return  # not downloaded, no card
                text = await self.stt.transcribe(await m.download_voice(), "voice.ogg")
                mins, secs = divmod(m.voice_seconds, 60)
                gist = VOICE_GIST.format(m=mins, s=secs) + text
            if not gist.strip():
                return  # photo, sticker, ...
            await self._reply_card(
                m.sender_name, gist, str(m.chat.marked_id), m.chat_title, m.msg_id
            )
            log.info("message %s -> card in %.2fs", m.msg_id, time.monotonic() - t0)
        except SttError as e:
            log.error("voice message %s not transcribed: %s", m.msg_id, type(e).__name__)
        except Exception as e:  # a handler error must not kill the Telethon update loop
            log.error("incoming message %s failed: %s", m.msg_id, type(e).__name__)

    # ── Ingest protocol ──────────────────────────────────────────────────
    async def inject(self, chat: str, text: str | None, voice_fixture: str | None) -> None:
        """Dev only: the same template card without Telegram (a fixture name is used as text)."""
        await self._reply_card(chat, text or voice_fixture or "", chat, chat, None)

    async def command(self, text: str) -> None:
        await self._card("command", "You", COMMAND_GIST + text, COMMAND_PROPOSAL, text, [])

    async def _transcribe(self, pcm: bytes) -> str:
        if self.stt is None:
            raise SttError("STT not configured")
        text = (await self.stt.transcribe(pcm_to_wav(pcm), "voice.wav")).strip()
        if not text:
            raise SttError("empty transcript")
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
            a.model_copy(update={"text": text}) if isinstance(a, TgSendMessage) else a
            for a in card.actions
        ]
        card = await self.hub.queue.set_pending(
            card_id, self.hub.now(), preview=_cut(text, PREVIEW_MAX), actions=actions
        )
        if card is not None:
            await self.hub.card_update(card)

    async def cancel_voice(self, purpose: Purpose, card_id: str | None) -> None:
        pass  # nothing is held between audio.start and audio.end
