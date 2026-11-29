"""External-world ports: Telethon and Google Calendar (live), fake.py (tests, replay)."""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class CalEvent:
    id: str
    title: str
    start: datetime
    end: datetime
    attendees: list[str]  # display names or emails, as the calendar gives them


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

    async def upcoming(self, start: datetime, end: datetime) -> list[CalEvent]:
        """Events that are not over by ``start`` and begin before ``end`` (F10). Read only.

        Like Google (``timeMin`` bounds the event END), an event already under way comes back
        too: a caller that wants only the coming ones filters on ``ev.start``."""
        ...


@dataclass(frozen=True)
class Mail:
    """One email as the agent sees it. ``text`` is plain text, cut; empty in the list answer."""

    id: str
    thread_id: str
    sender: str  # display name, or the address when there is none
    sender_email: str
    subject: str
    text: str = ""
    at: datetime | None = None
    from_me: bool = False


class GmailPort(Protocol):
    """Gmail (scopes gmail.readonly + gmail.send). Reading is for the agent; ``send_reply`` is
    called only by the executor for an approved card (INV-1)."""

    async def new_mail(self, since: datetime, limit: int) -> list[Mail]:
        """Unread Inbox mail from people (no newsletters: List-Unsubscribe, bulk headers,
        Promotions / Social / Updates / Forums) that came after ``since``; oldest first."""
        ...

    async def read(self, message_id: str) -> Mail: ...

    async def thread(self, thread_id: str, limit: int) -> list[Mail]:
        """The last ``limit`` mails of a thread with their text, oldest first."""
        ...

    async def own_mail(self, limit: int) -> list[Mail]:
        """The user's own latest outgoing mails with their text (writing style samples)."""
        ...

    async def send_reply(self, message_id: str, to_email: str, text: str) -> str:
        """Replies inside the thread of ``message_id`` to ``to_email``, which must be the From of
        that mail (Reply-To is ignored; a mismatch raises). Subject, In-Reply-To and References
        come from that mail. Returns the sent mail id. Not
        idempotent: a caller must not repeat it after a doubtful failure."""
        ...


class DrivePort(Protocol):
    """Docs the app itself created on Google Drive (scope drive.file sees nothing else)."""

    async def create_folder(self, name: str, parent: str | None = None) -> str: ...

    async def create_doc(self, name: str, parent: str, text: str) -> str:
        """A Google Doc with this starting text; returns its id."""
        ...

    async def is_alive(self, file_id: str) -> bool:
        """False when the file is gone or in the trash."""
        ...

    async def list_docs(self, folder_id: str) -> list[tuple[str, str]]:
        """(id, name) of the Docs in a folder, by name."""
        ...

    async def find(self, name: str, parent: str, limit: int = 10) -> list[tuple[str, str, str]]:
        """(id, name, link) of the files (not folders) lying directly in ``parent`` whose name
        contains ``name`` (empty: all of them), newest first, ``limit`` at most."""
        ...

    async def upload_file(self, name: str, mime: str, data: bytes, parent: str) -> tuple[str, str]:
        """A file as it is (no conversion) in ``parent``; returns (id, link)."""
        ...

    async def read_doc(self, doc_id: str) -> str: ...

    async def append_doc(self, doc_id: str, text: str) -> None: ...

    async def write_doc(self, doc_id: str, text: str) -> None:
        """Replaces the whole text (F27: a line is erased from a Doc)."""
        ...
