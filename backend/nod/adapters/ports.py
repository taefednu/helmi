"""External-world ports: Telethon and Google Calendar (live), fake.py (tests, replay)."""

from datetime import datetime
from typing import Protocol


class PortNotConnected(Exception):
    """Integration not linked yet; the message is shown to the user on the failed card."""


class TelegramPort(Protocol):
    async def send_message(self, chat_id: str, text: str, reply_to: int | None = None) -> int:
        """Send text; returns the sent message id."""
        ...

    async def send_link(self, chat_id: str, url: str, text: str | None = None) -> int: ...

    async def resolve_chat_title(self, chat_id: str) -> str: ...

    async def is_chat_allowed(self, chat_id: str) -> bool:
        """Chat policy (spec.md section 6); the executor re-checks it right before sending."""
        ...


class CalendarPort(Protocol):
    async def create_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        attendees: list[str] | None,
        event_key: str | None = None,
    ) -> str:
        """Returns the event id. The same ``event_key`` gives the same event (a retry never
        makes a second one)."""
        ...

    async def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        """Busy intervals (free/busy) inside [start, end)."""
        ...
