"""In-memory ports for tests, replay and dev. No network. Record calls; can be told to fail."""

from datetime import datetime
from typing import Any

from nod.adapters.ports import CalEvent, Mail


class _Fake:
    def __init__(self, fail_on: set[str] | None = None) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.fail_on = fail_on or set()  # method names that raise

    def _rec(self, name: str, *args: Any) -> None:
        self.calls.append((name, args))
        if name in self.fail_on:
            raise RuntimeError(f"fake {name} failed")


class FakeTelegram(_Fake):
    def __init__(
        self,
        fail_on: set[str] | None = None,
        allowed: bool | set[str] = True,
        titles: dict[str, str] | None = None,
    ) -> None:
        super().__init__(fail_on)
        self.allowed = allowed
        self.titles = titles or {}
        self._next_id = 1

    async def send_message(self, chat_id: str, text: str, reply_to: int | None = None) -> int:
        self._rec("send_message", chat_id, text, reply_to)
        return self._bump()

    async def send_link(self, chat_id: str, url: str, text: str | None = None) -> int:
        self._rec("send_link", chat_id, url, text)
        return self._bump()

    async def resolve_chat_title(self, chat_id: str) -> str:
        self._rec("resolve_chat_title", chat_id)
        return self.titles.get(chat_id, chat_id)

    async def is_chat_allowed(self, chat_id: str) -> bool:
        self._rec("is_chat_allowed", chat_id)
        return self.allowed if isinstance(self.allowed, bool) else chat_id in self.allowed

    def _bump(self) -> int:
        self._next_id += 1
        return self._next_id - 1


class FakeCalendar(_Fake):
    def __init__(self, fail_on: set[str] | None = None) -> None:
        super().__init__(fail_on)
        self.busy_slots: list[tuple[datetime, datetime]] = []  # what ``busy`` answers
        self.event_keys: list[str | None] = []
        self.events: list[CalEvent] = []  # what ``upcoming`` answers

    async def create_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        attendees: list[str] | None,
        event_key: str | None = None,
    ) -> str:
        self.event_keys.append(event_key)
        self._rec("create_event", title, start, end, attendees)
        return f"evt-{len(self.calls)}"

    async def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        self._rec("busy", start, end)
        return [(a, b) for a, b in self.busy_slots if a < end and b > start]

    async def upcoming(self, start: datetime, end: datetime) -> list[CalEvent]:
        self._rec("upcoming", start, end)
        return [e for e in self.events if e.end > start and e.start < end]  # as Google: by END


class FakeDrive(_Fake):
    """Drive in a dict: id -> {"name", "parent", "folder", "text", "trashed"}."""

    def __init__(self, fail_on: set[str] | None = None) -> None:
        super().__init__(fail_on)
        self.files: dict[str, dict[str, Any]] = {}

    def _new(self, name: str, parent: str | None, folder: bool, text: str) -> str:
        fid = f"f{len(self.files) + 1}"
        self.files[fid] = {
            "name": name, "parent": parent, "folder": folder, "text": text, "trashed": False,
        }  # fmt: skip
        return fid

    async def create_folder(self, name: str, parent: str | None = None) -> str:
        self._rec("create_folder", name, parent)
        return self._new(name, parent, True, "")

    async def create_doc(self, name: str, parent: str, text: str) -> str:
        self._rec("create_doc", name, parent)  # no text in the record: it is the user's notes
        return self._new(name, parent, False, text)

    async def is_alive(self, file_id: str) -> bool:
        self._rec("is_alive", file_id)
        f = self.files.get(file_id)
        return f is not None and not f["trashed"]

    async def list_docs(self, folder_id: str) -> list[tuple[str, str]]:
        self._rec("list_docs", folder_id)
        rows = [
            (f["name"], i) for i, f in self.files.items()
            if f["parent"] == folder_id and not f["folder"] and not f["trashed"]
        ]  # fmt: skip
        return [(i, n) for n, i in sorted(rows)]

    async def find(self, name: str, parent: str, limit: int = 10) -> list[tuple[str, str, str]]:
        self._rec("find", name)
        return [
            (i, f["name"], f"https://drive.fake/{i}") for i, f in reversed(self.files.items())
            if name.casefold() in f["name"].casefold() and not f["folder"] and not f["trashed"]
            and f["parent"] == parent
        ][:limit]  # fmt: skip

    async def upload_file(self, name: str, mime: str, data: bytes, parent: str) -> tuple[str, str]:
        self._rec("upload_file", name, len(data))  # never the bytes
        fid = self._new(name, parent, False, "")
        self.files[fid] |= {"mime": mime, "bytes": data}
        return fid, f"https://drive.fake/{fid}"

    async def read_doc(self, doc_id: str) -> str:
        self._rec("read_doc", doc_id)
        return str(self.files[doc_id]["text"])

    async def append_doc(self, doc_id: str, text: str) -> None:
        self._rec("append_doc", doc_id)
        self.files[doc_id]["text"] += "\n" + text

    async def write_doc(self, doc_id: str, text: str) -> None:
        self._rec("write_doc", doc_id)  # no text in the record
        self.files[doc_id]["text"] = text


class FakeGmail(_Fake):
    """Inbox in a list: ``inbox`` is what ``new_mail`` answers (already people only, as the real
    port filters mailings), ``sent`` is (message id, text) of every reply."""

    def __init__(self, fail_on: set[str] | None = None) -> None:
        super().__init__(fail_on)
        self.inbox: list[Mail] = []
        self.sent: list[tuple[str, str]] = []
        self.to: list[str] = []  # the address of every reply

    async def new_mail(self, since: datetime, limit: int) -> list[Mail]:
        self._rec("new_mail", since)
        return [m for m in self.inbox if m.at is None or m.at > since][:limit]

    async def read(self, message_id: str) -> Mail:
        self._rec("read", message_id)
        return next(m for m in self.inbox if m.id == message_id)

    async def thread(self, thread_id: str, limit: int) -> list[Mail]:
        self._rec("thread", thread_id)
        return [m for m in self.inbox if m.thread_id == thread_id][-limit:]

    async def own_mail(self, limit: int) -> list[Mail]:
        self._rec("own_mail")
        return [m for m in self.inbox if m.from_me][-limit:]

    async def send_reply(self, message_id: str, to_email: str, text: str) -> str:
        self._rec("send_reply", message_id, to_email)  # no text in the record
        self.sent.append((message_id, text))
        self.to.append(to_email)
        return f"sent-{len(self.sent)}"
