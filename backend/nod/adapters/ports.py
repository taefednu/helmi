"""External-world ports: Telethon and Google Calendar (live), fake.py (tests, replay)."""

from datetime import datetime
from typing import Protocol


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
        self, title: str, start: datetime, end: datetime, attendees: list[str] | None
    ) -> str:
        """Returns the event id."""
        ...
