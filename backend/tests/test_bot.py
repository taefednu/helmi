import json
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime
from typing import Any

import aiosqlite
import httpx
import pytest

from nod.bot import Bot, BoundBot
from nod.db import OWNER_ID, open_db
from nod.gateway import Hub
from nod.settings import Settings
from nod.users import Users

OWNER = 777  # the owner's Telegram id (users.tg_user_id of u1)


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


async def _no_hub(uid: str) -> Hub:
    raise AssertionError("the bot never builds a hub")


async def make(
    db: aiosqlite.Connection,
    api: Callable[[httpx.Request], httpx.Response],
    token: str = "T",
    **env: str,
) -> tuple[Bot, Users]:
    s = Settings.model_validate({"TELEGRAM_BOT_TOKEN": token, **env})
    users = Users(db, s, lambda: datetime(2026, 11, 27, tzinfo=UTC), _no_hub)
    assert await users.claim_tg_user(OWNER_ID, OWNER)
    return Bot(users, s, httpx.MockTransport(api)), users


async def chat_of(users: Users, uid: str = OWNER_ID) -> int | None:
    u = await users.get(uid)
    return None if u is None else u.bot_chat_id


async def test_owner_start_stores_chat_and_send_uses_it(db: aiosqlite.Connection) -> None:
    api = Api()
    bot, users = await make(db, api)
    api.updates = [start(OWNER, OWNER, 2)]
    await bot.poll_once()
    assert await chat_of(users) == OWNER
    assert await bot.for_user(OWNER_ID).send("hi") == 5
    assert api.calls[-1] == ("sendMessage", {"chat_id": OWNER, "text": "hi"})


async def test_stranger_gets_a_pending_user_and_a_link_not_the_owners_chat(
    db: aiosqlite.Connection,
) -> None:
    api = Api()
    bot, users = await make(db, api, NOD_PUBLIC_URL="https://h.example")
    api.updates = [start(999, 999)]
    await bot.poll_once()
    assert await chat_of(users) is None  # the owner's chat is untouched
    new = await users.by_tg_user(999)
    assert new is not None and new.pending and new.id != OWNER_ID and new.bot_chat_id == 999
    sent = [c for c in api.calls if c[0] == "sendMessage"]
    assert sent[0][1]["chat_id"] == 999 and "https://h.example/m?k=" in sent[0][1]["text"]
    assert await bot.for_user(OWNER_ID).send("hi") is None  # no chat saved for the owner


async def test_send_goes_only_to_that_users_chat(db: aiosqlite.Connection) -> None:
    api = Api()
    bot, users = await make(db, api, NOD_PUBLIC_URL="https://h.example")
    api.updates = [start(OWNER, OWNER, 1), start(999, 999, 2)]
    await bot.poll_once()
    other = await users.by_tg_user(999)
    assert other is not None
    api.calls.clear()
    await bot.for_user(other.id).send("for B")
    await bot.for_user(OWNER_ID).send("for A")
    assert [c[1]["chat_id"] for c in api.calls] == [999, OWNER]


async def test_send_retries_once_then_gives_up_quietly(
    db: aiosqlite.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    api = Api()
    bot, _ = await make(db, api)
    api.updates = [start(OWNER, OWNER)]
    await bot.poll_once()
    api.calls.clear()
    api.fail = [500]
    bound: BoundBot = bot.for_user(OWNER_ID)
    assert await bound.send("secret text") == 5  # the second try went through
    assert [c[0] for c in api.calls] == ["sendMessage", "sendMessage"]
    api.fail = [500, 500]
    assert await bound.send("secret text") is None
    assert "secret text" not in caplog.text


async def test_no_token_is_disabled(db: aiosqlite.Connection) -> None:
    api = Api()
    bot, _ = await make(db, api, token="")
    assert not bot.enabled
    assert await bot.for_user(OWNER_ID).send("hi") is None
    assert api.calls == []


async def test_start_only_in_own_private_chat_and_exact_command(
    db: aiosqlite.Connection,
) -> None:
    api = Api()
    bot, users = await make(db, api)
    api.updates = [
        start(OWNER, -100, 1, kind="group"),  # the owner in a group: not a private chat
        start(OWNER, 5, 2, kind="private"),  # chat id differs from the sender's
        start(OWNER, OWNER, 3, text="/startx"),
        start(OWNER, OWNER, 4, text="/startfoo bar"),
    ]
    await bot.poll_once()
    assert await chat_of(users) is None
    api.updates = [start(OWNER, OWNER, 5, text="/start@helmi_bot")]
    await bot.poll_once()
    assert await chat_of(users) == OWNER


async def test_known_user_start_gets_a_reply(db: aiosqlite.Connection) -> None:
    api = Api()
    bot, _ = await make(db, api)
    api.updates = [start(OWNER, OWNER, 2)]
    await bot.poll_once()
    sent = [c for c in api.calls if c[0] == "sendMessage"]
    assert len(sent) == 1 and sent[0][1]["chat_id"] == OWNER
