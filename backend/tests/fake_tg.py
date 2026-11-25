"""In-memory TgClient for tests: no Telethon client, no network, no session file."""

import asyncio
from collections.abc import Awaitable, Callable

from nod.adapters.tg_client import IncomingMessage, PasswordNeeded, TgFloodWait, WrongPassword
from nod.chat_policy import ChatInfo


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
        self.outcomes: asyncio.Queue[str] = asyncio.Queue()  # "timeout" | "password" | "ok"
        self.qr = FakeQr(self.outcomes)
        self.password = "right"
        self.sent: list[tuple[str, str, int | None]] = []
        self.floods: list[int] = []  # FloodWait seconds to raise on the next sends, in order
        self.infos: dict[str, ChatInfo] = {}
        self.archived: set[str] = set()
        self.handler: Callable[[IncomingMessage], Awaitable[None]] | None = None

    async def connect(self) -> None:
        pass

    async def disconnect(self) -> None:
        pass

    async def is_authorized(self) -> bool:
        return self.authorized

    async def qr_login(self) -> FakeQr:
        return self.qr

    async def sign_in_password(self, password: str) -> None:
        if password != self.password:
            raise WrongPassword

    def on_message(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None:
        self.handler = handler

    async def chat_info(self, chat_id: str) -> ChatInfo:
        return self.infos[chat_id]

    async def is_archived(self, chat_id: str) -> bool:
        return chat_id in self.archived

    async def title(self, chat_id: str) -> str:
        return f"title-{chat_id}"

    async def send_text(self, chat_id: str, text: str, reply_to: int | None) -> int:
        if self.floods:
            raise TgFloodWait(self.floods.pop(0))
        self.sent.append((chat_id, text, reply_to))
        return len(self.sent)

    async def send_link(self, chat_id: str, url: str, text: str | None) -> int:
        return await self.send_text(chat_id, f"{text} {url}", None)
