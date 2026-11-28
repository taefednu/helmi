"""T14: dev doors closed in live, CORS from the public URL, bot signup and spend ceilings, and the
bot's «stop reading» button through the real app (F27-5). Fake Bot API; no network."""

import json
import time
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from nod import bot_cards as bc
from nod.app import create_app
from nod.db import OWNER_ID
from nod.schemas import Card
from nod.settings import Settings

SECRET, OWNER_TG, PUBLIC = "s3cret", 777, "https://helmi.example.org"


def _s(mode: str, **kw: Any) -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        mode=mode, db_path=":memory:", expiry_check_seconds=3600, **kw,
    )  # fmt: skip


class Api:
    """Fake Bot API: each queued update is handed out once."""

    def __init__(self) -> None:
        self.queue: list[dict[str, Any]] = []
        self.sent: list[dict[str, Any]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        method = req.url.path.rsplit("/", 1)[1]
        body = json.loads(req.content)
        if method == "getUpdates":
            out, self.queue = self.queue, []
            return httpx.Response(200, json={"ok": True, "result": out})
        if method == "sendMessage":
            self.sent.append(body)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9, "username": "b"}})


@pytest.fixture
def bot_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Callable[..., Any]]:
    monkeypatch.chdir(tmp_path)
    stack: list[TestClient] = []

    def make(**kw: Any) -> tuple[TestClient, Api]:
        api = Api()
        s = _s("live", telegram_bot_token="T", bot_callback_secret=SECRET, public_url=PUBLIC, **kw)
        c = TestClient(create_app(s, bot_transport=httpx.MockTransport(api)))
        c.__enter__()
        stack.append(c)
        return c, api

    yield make
    for c in stack:
        c.__exit__(None, None, None)


def _wait(cond: Callable[[], bool]) -> None:
    end = time.monotonic() + 8
    while not cond():
        assert time.monotonic() < end, "bot did not react"
        time.sleep(0.05)


def _start(frm: int) -> dict[str, Any]:
    return {"update_id": frm, "message": {"from": {"id": frm}, "text": "/start",
                                          "chat": {"id": frm, "type": "private"}}}  # fmt: skip


def test_live_closes_dev_doors_and_replay_keeps_inject() -> None:
    with TestClient(create_app(_s("live"))) as c:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert c.get(path).status_code == 404
        # a valid caller still gets 404 from inject, not 202/400/503
        pair = c.post("/api/pair/start").json()
        assert c.portal.call(c.app.state.users.pair_confirm, OWNER_ID, pair["code"])  # type: ignore[union-attr,attr-defined]
        tok = c.get(f"/api/pair/{pair['pair_id']}").json()["token"]
        r = c.post(f"/api/dev/inject?token={tok}", json={"chat": "c", "text": "x"})
        assert r.status_code == 404
    with TestClient(create_app(_s("mock"))) as c:
        assert c.get("/openapi.json").status_code == 200  # docs stay in dev
    with TestClient(create_app(_s("replay", replay_time_scale=0))) as c:
        r = c.post("/api/dev/inject", json={"chat": "c", "text": "x"})
        assert r.status_code == 202


def test_cors_any_origin_by_default_explicit_list_when_set() -> None:
    """The plugin's origin (Even app WebView, simulator on localhost) is unknown: a public URL alone
    must not lock it out. An explicit NOD_CORS_ORIGINS still narrows it."""
    with TestClient(create_app(_s("mock", public_url=PUBLIC))) as c:
        h = c.get("/api/status", headers={"Origin": "http://localhost:5141"}).headers
        assert h.get("access-control-allow-origin") == "*"
        assert "access-control-allow-credentials" not in h
    with TestClient(create_app(_s("mock", cors_origins=["https://a.example"]))) as c:
        h = c.get("/api/status", headers={"Origin": "https://a.example"}).headers
        assert h.get("access-control-allow-origin") == "https://a.example"
        h = c.get("/api/status", headers={"Origin": "https://evil.example"}).headers
        assert "access-control-allow-origin" not in h


def test_51st_start_in_a_day_makes_no_user_and_gets_a_polite_answer(
    bot_app: Callable[..., Any],
) -> None:
    c, api = bot_app()
    assert Settings(_env_file=None).new_users_per_day == 50  # pyright: ignore[reportCallIssue]
    users = c.app.state.users  # type: ignore[attr-defined]
    portal: Any = c.portal
    for i in range(50):
        portal.call(users.create_pending, 1000 + i, 1000 + i)
    assert portal.call(users.new_today) == 50
    api.queue.append(_start(5551))
    _wait(lambda: any(m["chat_id"] == 5551 for m in api.sent))
    assert portal.call(users.by_tg_user, 5551) is None
    assert portal.call(users.new_today) == 50
    assert "new people" in next(m["text"] for m in api.sent if m["chat_id"] == 5551)


def test_bot_stop_button_writes_the_privacy_rule(bot_app: Callable[..., Any]) -> None:
    c, api = bot_app()
    users = c.app.state.users  # type: ignore[attr-defined]
    portal: Any = c.portal
    assert portal.call(users.claim_tg_user, OWNER_ID, OWNER_TG)
    portal.call(users.set_bot_chat, OWNER_ID, OWNER_TG)
    hub = c.app.state.hub  # type: ignore[attr-defined]
    now = datetime.now(UTC)
    card = Card.model_validate({
        "id": f"01J{1:023d}", "version": 1, "status": "pending", "created_at": now,
        "source": "incoming", "from": "Sam", "gist": "g", "proposal": "Reply",
        "preview": "hi", "agent_id": None,
        "actions": [{"kind": "tg.send_message", "chat_id": "c1", "chat_title": "Sam",
                     "text": "hi"}],
    })  # fmt: skip
    portal.call(hub.queue.create, card, now)
    assert "c1" not in portal.call(hub.rules.all)
    data = bc.callback_data(SECRET, OWNER_TG, card.id, card.version, "stop")
    api.queue.append({"update_id": 1, "callback_query": {
        "id": "q1", "from": {"id": OWNER_TG}, "data": data,
        "message": {"message_id": 50, "chat": {"id": OWNER_TG}}}})  # fmt: skip
    _wait(lambda: "c1" in portal.call(hub.rules.all))
    assert portal.call(hub.rules.all)["c1"] == "block"


async def test_shared_daily_ceiling_stops_a_user_under_their_own_limit() -> None:
    from nod.db import UserDb, open_db
    from nod.spend import Spend

    conn = await open_db(":memory:")
    now = datetime(2026, 11, 28, 12, tzinfo=UTC)

    async def rest() -> None:
        pass

    async def total() -> int:
        return 900

    mine = Spend(UserDb(conn, OWNER_ID), lambda: now, 1000, rest, total, 800)
    assert await mine.exceeded()  # all users together are over 800, though this user used 0
    assert not await Spend(UserDb(conn, OWNER_ID), lambda: now, 1000, rest, total, 0).exceeded()
    await conn.close()
