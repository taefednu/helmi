"""In-memory TgClient for tests: no Telethon client, no network, no session file."""

import asyncio
from collections.abc import Awaitable, Callable

from nod.adapters.tg_client import (
    BadPhone,
    CodeExpired,
    Dialog,
    Folder,
    IncomingMessage,
    PasswordNeeded,
    PhotoUnavailable,
    RecentMessage,
    TgFloodWait,
    WrongCode,
    WrongPassword,
)
from nod.chat_policy import ChatInfo
from nod.schemas import link_body


class FakeQr:
    def __init__(self, outcomes: "asyncio.Queue[str]") -> None:
        self.n = 1
        self.recreated = 0
        self._outcomes = outcomes

    @property
    def url(self) -> str:
        return f"tg://login?token=T{self.n}"

    async def wait(self) -> None:
        out = await self._outcomes.get()
        if out == "timeout":
            raise TimeoutError
        if out == "password":
            raise PasswordNeeded

    async def recreate(self) -> None:
        self.n += 1
        self.recreated += 1


class FakeTg:
    def __init__(self, authorized: bool = False) -> None:
        self.authorized = authorized
        self.owner_id = 777
        self.lang_code: str | None = None
        self.logged_out = False
        self.outcomes: asyncio.Queue[str] = asyncio.Queue()  # "timeout" | "password" | "ok"
        self.qr = FakeQr(self.outcomes)
        self.password = "right"
        self.phone, self.code, self.code_hash = "+10000000000", "12345", "H1"
        self.needs_2fa = False
        self.code_expired = False
        self.code_floods: list[int] = []  # FloodWait seconds for the next send_code calls
        self.sent: list[tuple[str, str, int | None]] = []
        self.floods: list[int] = []  # FloodWait seconds to raise on the next sends, in order
        self.profile: tuple[str | None, tuple[str, ...]] = (None, ())  # username, names
        self.infos: dict[str, ChatInfo] = {}
        self.archived: set[str] = set()
        self.read_max: dict[str, int] = {}  # chat id -> read_outbox_max_id
        self.read_fails = False
        self.own_texts: dict[str, list[str]] = {}  # chat id -> user's texts, newest first
        self.history_calls: list[tuple[str, int, int]] = []  # (chat_id, limit, scan)
        self.lookups: list[str] = []  # every chat_id any method was asked about
        self.media_downloads = 0
        self.photo_hangs = False  # download_photo never returns
        self.photos: dict[tuple[str, int], bytes] = {}  # (chat id, msg id) -> photo bytes
        self.photo_calls: list[tuple[str, int, int]] = []  # (chat_id, msg_id, max_bytes)
        self.dialogs: list[tuple[str, str]] = []  # (marked chat id, title) for find_chats
        self.all_dialogs: list[Dialog] = []  # for dialogs() (the phone's chat picker)
        self.folder_list: list[Folder] = []  # F27: the user's Telegram folders
        self.history: dict[str, list[RecentMessage]] = {}  # chat id -> messages, oldest first
        self.range_calls: list[tuple[str, int, int, int]] = []  # (chat_id, first, last, limit)
        self.typing_handlers: list[Callable[[str], Awaitable[None]]] = []
        # like Telethon: every add_event_handler call adds one more handler
        self.handlers: list[Callable[[IncomingMessage], Awaitable[None]]] = []
        self.out_handlers: list[Callable[[IncomingMessage], Awaitable[None]]] = []

    async def folders(self) -> list[Folder]:
        return list(self.folder_list)

    async def connect(self) -> None:
        pass

    async def disconnect(self) -> None:
        pass

    async def log_out(self) -> None:
        self.logged_out = True

    async def is_authorized(self) -> bool:
        return self.authorized

    async def my_id(self) -> int:
        return self.owner_id

    async def my_profile(self) -> tuple[str | None, tuple[str, ...]]:
        return self.profile

    async def my_lang(self) -> str | None:
        return self.lang_code

    async def qr_login(self) -> FakeQr:
        return self.qr

    async def sign_in_password(self, password: str) -> None:
        if password != self.password:
            raise WrongPassword

    async def send_code(self, phone: str) -> str:
        if self.code_floods:
            raise TgFloodWait(self.code_floods.pop(0))
        if phone != self.phone:
            raise BadPhone
        return self.code_hash

    async def sign_in_code(self, phone: str, code: str, code_hash: str) -> None:
        if self.code_expired:
            raise CodeExpired
        if (phone, code, code_hash) != (self.phone, self.code, self.code_hash):
            raise WrongCode
        if self.needs_2fa:
            raise PasswordNeeded
        self.authorized = True

    def on_message(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None:
        self.handlers.append(handler)

    def on_outgoing(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None:
        self.out_handlers.append(handler)

    def on_typing(self, handler: Callable[[str], Awaitable[None]]) -> None:
        self.typing_handlers.append(handler)

    @property
    def handler(self) -> Callable[[IncomingMessage], Awaitable[None]] | None:
        return self.handlers[0] if self.handlers else None

    async def chat_info(self, chat_id: str) -> ChatInfo:
        self.lookups.append(chat_id)
        return self.infos[chat_id]

    async def is_archived(self, chat_id: str) -> bool:
        return chat_id in self.archived

    async def read_outbox_max_id(self, chat_id: str) -> int:
        if self.read_fails:
            raise RuntimeError("fake read_outbox_max_id failed")
        return self.read_max.get(chat_id, 0)

    async def title(self, chat_id: str) -> str:
        return f"title-{chat_id}"

    async def find_chats(self, name: str) -> list[tuple[str, str]]:
        return [d for d in self.dialogs if name.strip().lower() in d[1].lower()]

    async def list_dialogs(self, query: str, limit: int) -> list[Dialog]:
        return [d for d in self.all_dialogs if query.strip().lower() in d.title.lower()][:limit]

    async def send_text(self, chat_id: str, text: str, reply_to: int | None) -> int:
        if self.floods:
            raise TgFloodWait(self.floods.pop(0))
        self.sent.append((chat_id, text, reply_to))
        return len(self.sent)

    async def send_link(self, chat_id: str, url: str, text: str | None) -> int:
        return await self.send_text(chat_id, link_body(text, url), None)

    async def my_recent_texts(self, chat_id: str, limit: int, scan: int) -> list[str]:
        self.lookups.append(chat_id)
        self.history_calls.append((chat_id, limit, scan))
        return self.own_texts.get(chat_id, [])[:limit]

    async def recent_messages(self, chat_id: str, limit: int) -> list[RecentMessage]:
        self.lookups.append(chat_id)
        return self.history.get(chat_id, [])[-limit:]

    async def messages_between(
        self, chat_id: str, first_id: int, last_id: int, limit: int
    ) -> list[RecentMessage]:
        self.lookups.append(chat_id)
        self.range_calls.append((chat_id, first_id, last_id, limit))
        got = [m for m in self.history.get(chat_id, []) if first_id <= m.msg_id <= last_id]
        return got[-limit:]

    async def download_photo(self, chat_id: str, msg_id: int, max_bytes: int) -> bytes:
        self.photo_calls.append((chat_id, msg_id, max_bytes))
        if self.photo_hangs:
            await asyncio.Event().wait()
        data = self.photos.get((chat_id, msg_id))
        if data is None or len(data) > max_bytes:
            raise PhotoUnavailable
        self.media_downloads += 1
        return data
