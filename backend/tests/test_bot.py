import json
from collections.abc import AsyncGenerator, Callable
from typing import Any

import aiosqlite
import httpx
import pytest

from nod.bot import Bot
from nod.db import open_db
from nod.settings import Settings

OWNER = 777


class Api:
    """Fake Bot API: records calls, answers by method."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.updates: list[dict[str, Any]] = []
        self.fail: list[int] = []  # status codes to answer with first

    def __call__(self, req: httpx.Request) -> httpx.Response:
        method = req.url.path.rsplit("/", 1)[1]
        self.calls.append((method, json.loads(req.content)))
        if self.fail:
            return httpx.Response(self.fail.pop(0), json={"ok": False})
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": self.updates})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 5}})


async def owner() -> int | None:
    return OWNER


def start(
    uid: int, chat: int, upd: int = 1, text: str = "/start", kind: str = "private"
) -> dict[str, Any]:
    msg = {"text": text, "from": {"id": uid}, "chat": {"id": chat, "type": kind}}
    return {"update_id": upd, "message": msg}


@pytest.fixture
async def db() -> AsyncGenerator[aiosqlite.Connection]:
    conn = await open_db(":memory:")
    yield conn
    await conn.close()


def make(
    db: aiosqlite.Connection, api: Callable[[httpx.Request], httpx.Response], token: str = "T"
) -> Bot:
    s = Settings.model_validate({"TELEGRAM_BOT_TOKEN": token})
    return Bot(db, s, owner, httpx.MockTransport(api))


async def test_owner_start_stores_chat_and_send_uses_it(db: aiosqlite.Connection) -> None:
    api = Api()
    bot = make(db, api)
    api.updates = [start(999, 1), start(OWNER, OWNER, 2)]  # a stranger first, then the owner
    await bot.poll_once()
    assert await bot.chat_id() == OWNER
    assert await bot.send("hi") == 5
    assert api.calls[-1] == ("sendMessage", {"chat_id": OWNER, "text": "hi"})


async def test_stranger_start_is_ignored(db: aiosqlite.Connection) -> None:
    api = Api()
    bot = make(db, api)
    api.updates = [start(999, 1)]
    await bot.poll_once()
    assert await bot.chat_id() is None
    assert await bot.send("hi") is None


async def test_send_retries_once_then_gives_up_quietly(
    db: aiosqlite.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    api = Api()
    bot = make(db, api)
    api.updates = [start(OWNER, OWNER)]
    await bot.poll_once()
    api.calls.clear()
    api.fail = [500]
    assert await bot.send("secret text") == 5  # the second try went through
    assert [c[0] for c in api.calls] == ["sendMessage", "sendMessage"]
    api.fail = [500, 500]
    assert await bot.send("secret text") is None
    assert "secret text" not in caplog.text


async def test_no_token_is_disabled(db: aiosqlite.Connection) -> None:
    api = Api()
    bot = make(db, api, token="")
    assert not bot.enabled
    assert await bot.send("hi") is None
    assert api.calls == []


async def test_start_only_in_owners_own_private_chat_and_exact_command(
    db: aiosqlite.Connection,
) -> None:
    api = Api()
    bot = make(db, api)
    api.updates = [
        start(OWNER, -100, 1, kind="group"),  # the owner in a group: not a private chat
        start(OWNER, 5, 2, kind="private"),  # chat id differs from the sender's
        start(OWNER, OWNER, 3, text="/startx"),
        start(OWNER, OWNER, 4, text="/startfoo bar"),
    ]
    await bot.poll_once()
    assert await bot.chat_id() is None
    api.updates = [start(OWNER, OWNER, 5, text="/start@helmi_bot")]
    await bot.poll_once()
    assert await bot.chat_id() == OWNER
