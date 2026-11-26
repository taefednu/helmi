"""Helmi bot (Telegram Bot API): tells the owner a card is waiting while Helmi is closed.

Write-only to the owner's own chat with the bot; it never touches other chats. The chat id comes
from the first ``/start`` sent by the owner's Telegram account (strangers are ignored) and is the
only thing stored. Message texts are never logged or stored. The token sits in the URL, so the
httpx request log is silenced.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import aiosqlite
import httpx

from nod.settings import Settings

log = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines carry the bot token

_START = re.compile(r"/start(@\w+)?(\s.*)?", re.DOTALL)  # not /startfoo


class Bot:
    def __init__(
        self,
        db: aiosqlite.Connection,
        settings: Settings,
        owner_id: Callable[[], Awaitable[int | None]],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.owner_id = owner_id  # None until Telegram is connected: /start is ignored till then
        token = settings.telegram_bot_token.get_secret_value()
        self.enabled = bool(token)
        self._http = httpx.AsyncClient(
            base_url=f"https://api.telegram.org/bot{token}/",
            timeout=settings.bot_timeout_seconds,
            transport=transport,
        )
        self._offset = 0
        if not self.enabled:
            log.warning("no TELEGRAM_BOT_TOKEN: Helmi bot notifications are off")

    async def close(self) -> None:
        await self._http.aclose()

    async def chat_id(self) -> int | None:
        async with self.db.execute("SELECT chat_id FROM bot_chat WHERE id = 1") as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else None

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

    async def send(self, text: str) -> int | None:
        """Send to the owner's chat; returns the message id, None if not possible."""
        if not self.enabled or (chat := await self.chat_id()) is None:
            return None
        res = await self._call("sendMessage", {"chat_id": chat, "text": text})
        return int(res["message_id"]) if res else None

    async def edit(self, message_id: int, text: str) -> bool:
        if not self.enabled or (chat := await self.chat_id()) is None:
            return False
        body = {"chat_id": chat, "message_id": message_id, "text": text}
        return await self._call("editMessageText", body) is not None

    async def poll_once(self) -> None:
        """One long-poll of getUpdates; the owner's ``/start`` stores the chat."""
        wait = self.settings.bot_poll_seconds
        updates: list[dict[str, Any]] | None = await self._call(
            "getUpdates",
            {"offset": self._offset, "timeout": wait, "allowed_updates": ["message"]},
            wait_s=wait + self.settings.bot_timeout_seconds,
            retry=False,
        )
        for u in updates or []:
            self._offset = max(self._offset, int(u["update_id"]) + 1)
            m: dict[str, Any] = u.get("message") or {}
            if not _START.fullmatch(str(m.get("text", ""))):
                continue
            chat: dict[str, Any] = m.get("chat") or {}
            sender = _sender(m)
            # only the owner's own private chat: in a group the bot would write to strangers
            if chat.get("type") != "private" or chat.get("id") != sender:
                continue
            if (owner := await self.owner_id()) is None or sender != owner:
                continue
            await self.db.execute(
                "INSERT INTO bot_chat (id, chat_id) VALUES (1, ?) "
                "ON CONFLICT(id) DO UPDATE SET chat_id = excluded.chat_id",
                (int(chat["id"]),),
            )
            await self.db.commit()
            log.info("bot: owner chat saved")

    async def run(self) -> None:
        while self.enabled:
            await self.poll_once()
            await asyncio.sleep(1)  # keeps a failing getUpdates from spinning


def _sender(m: dict[str, Any]) -> Any:
    frm: dict[str, Any] = m.get("from") or {}
    return frm.get("id")
