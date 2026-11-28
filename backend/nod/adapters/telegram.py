"""Real Telegram: the login state (QR flow) and the TelegramPort. Called by the executor only.

Logs carry error type names only: no message text, QR urls, tokens or passwords.
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import Literal

from nod.adapters.tg_client import (
    BadPhone,
    CodeExpired,
    PasswordNeeded,
    TgClient,
    TgFloodWait,
    WrongCode,
    WrongPassword,
)
from nod.chat_policy import allowed
from nod.chat_rules import ChatRules
from nod.settings import Settings

log = logging.getLogger(__name__)

LinkState = Literal["not_configured", "login", "password", "connected", "error"]


class TelegramNotConnected(Exception):
    """Telegram is not configured or not signed in yet."""


class TelegramLink:
    """Owns the client and the login state. The QR flow is ONE background task: Telethon's
    ``wait()`` must be running while the code is scanned (qrlogin.py), HTTP only reads state."""

    def __init__(
        self,
        client: TgClient | None,
        on_connected: Callable[[TgClient], Awaitable[None]] | None = None,
        qr_refresh_seconds: float = 25.0,
    ) -> None:
        self.client = client
        self.state: LinkState = "not_configured" if client is None else "login"
        self.qr_url: str | None = None
        self.qr_refresh_seconds = qr_refresh_seconds
        self.qr_shown_at = 0.0  # monotonic time the current code appeared
        self._on_connected = on_connected
        self._task: asyncio.Task[None] | None = None
        self._code_hash: str | None = None  # phone fallback; in memory only

    @property
    def connected(self) -> bool:
        return self.state == "connected"

    @property
    def mid_signin(self) -> bool:
        """A code or a 2FA password is awaited, or the QR flow runs: the user is mid sign-in."""
        return (
            self.state == "password"
            or self._code_hash is not None
            or (self._task is not None and not self._task.done())
        )

    async def start(self) -> None:
        """Connect; an already signed-in session goes straight to ``connected``."""
        if self.client is None:
            return
        try:
            await self.client.connect()
            if await self.client.is_authorized():
                await self._set_connected()
            else:
                self.state = "login"
        except Exception as e:
            log.error("telegram connect failed: %s", type(e).__name__)
            self.state = "error"

    async def _set_connected(self) -> None:
        assert self.client is not None
        self.state, self.qr_url = "connected", None
        if self._on_connected is not None:
            try:
                await self._on_connected(self.client)
            except Exception as e:
                log.error("telegram on_connected failed: %s", type(e).__name__)

    async def begin_login(self) -> None:
        """Idempotent: starts the QR flow unless it is running or already done."""
        if self.client is None or self.connected or self.state == "password":
            return
        if self._task is None or self._task.done():
            if self.state == "error":  # retry: the connection may have been down
                await self.start()
                if self.connected or self.state == "error":
                    return
            self.state = "login"
            self._task = asyncio.create_task(self._qr_loop())

    async def _qr_loop(self) -> None:
        assert self.client is not None
        try:
            qr = await self.client.qr_login()
            self._show(qr.url)
            while True:
                try:
                    async with asyncio.timeout(self.qr_refresh_seconds):
                        await qr.wait()
                    break
                except TimeoutError:  # not scanned in time: a fresh code
                    await qr.recreate()
                    self._show(qr.url)
            await self._set_connected()
        except PasswordNeeded:
            self.state, self.qr_url = "password", None
        except Exception as e:
            log.error("telegram qr login failed: %s", type(e).__name__)
            self.state, self.qr_url = "error", None

    def _show(self, url: str) -> None:
        self.qr_url, self.qr_shown_at = url, time.monotonic()

    def qr_refresh_in(self) -> int:
        """Whole seconds until the current code is replaced (for the page countdown)."""
        left = self.qr_shown_at + self.qr_refresh_seconds - time.monotonic()
        return max(0, round(left))

    async def send_code(self, phone: str) -> str | None:
        """Phone fallback, step 1. None = code sent; else an error key for the page.
        The number is passed to Telegram and never logged or kept."""
        if self.client is None or self.state != "login":
            return "failed"
        try:
            self._code_hash = await self.client.send_code(phone)
        except BadPhone:
            return "bad_phone"
        except TgFloodWait:
            return "flood"
        except Exception as e:
            log.error("telegram send code failed: %s", type(e).__name__)
            return "failed"
        return None

    async def submit_code(self, phone: str, code: str) -> str | None:
        """Phone fallback, step 2. None = signed in, or the 2FA password is next (``state``)."""
        if self.client is None or self.state != "login" or self._code_hash is None:
            return "failed"
        try:
            await self.client.sign_in_code(phone, code, self._code_hash)
        except PasswordNeeded:
            self._stop_qr()
            self.state, self.qr_url = "password", None
            return None
        except WrongCode:
            return "wrong_code"
        except CodeExpired:
            self._code_hash = None
            return "expired"
        except TgFloodWait:
            return "flood"
        except Exception as e:
            log.error("telegram code sign-in failed: %s", type(e).__name__)
            return "failed"
        self._code_hash = None
        self._stop_qr()
        await self._set_connected()
        return None

    def _stop_qr(self) -> None:
        if self._task is not None:
            self._task.cancel()

    async def submit_password(self, password: str) -> bool:
        """The 2FA password goes straight to Telegram; it is not logged or kept."""
        if self.client is None or self.state != "password":
            return False
        try:
            await self.client.sign_in_password(password)
        except WrongPassword:
            return False
        except Exception as e:
            log.error("telegram password sign-in failed: %s", type(e).__name__)
            self.state = "error"
            return False
        await self._set_connected()
        return True

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception as e:
                log.error("telegram disconnect failed: %s", type(e).__name__)


class LiveTelegramPort:
    """TelegramPort over the link. Every send waits a human pause first (anti-ban, spec.md
    section 6). One FloodWait up to ``tg_floodwait_max_seconds`` is waited out and retried once;
    a longer one propagates, so the executor fails the card."""

    def __init__(
        self,
        link: TelegramLink,
        settings: Settings,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        uniform: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self._link, self._s = link, settings
        self._sleep, self._uniform = sleep, uniform
        self.rules: ChatRules | None = None  # the user's F27 rules: set by the app per hub

    def _client(self) -> TgClient:
        if self._link.client is None or not self._link.connected:
            raise TelegramNotConnected("Telegram not connected")
        return self._link.client

    async def _send(self, op: Callable[[TgClient], Awaitable[int]]) -> int:
        c = self._client()
        await self._sleep(
            self._uniform(self._s.tg_send_delay_min_ms, self._s.tg_send_delay_max_ms) / 1000
        )
        try:
            async with asyncio.timeout(self._s.tg_send_timeout_seconds):
                return await op(c)
        except TgFloodWait as e:
            if e.seconds > self._s.tg_floodwait_max_seconds:
                raise
            log.warning("telegram flood wait %ss, retrying once", e.seconds)
            await self._sleep(e.seconds)
            async with asyncio.timeout(self._s.tg_send_timeout_seconds):
                return await op(c)

    async def send_message(self, chat_id: str, text: str, reply_to: int | None = None) -> int:
        return await self._send(lambda c: c.send_text(chat_id, text, reply_to))

    async def send_link(self, chat_id: str, url: str, text: str | None = None) -> int:
        return await self._send(lambda c: c.send_link(chat_id, url, text))

    async def resolve_chat_title(self, chat_id: str) -> str:
        return await self._client().title(chat_id)

    async def is_chat_allowed(self, chat_id: str) -> bool:
        c = self._client()
        info = await c.chat_info(chat_id)
        if self.rules is not None:  # F27: the same gate as reading (one place of truth)
            return await self.rules.permits(info, lambda: c.is_archived(chat_id))
        return await allowed(info, self._s, lambda: c.is_archived(chat_id))
