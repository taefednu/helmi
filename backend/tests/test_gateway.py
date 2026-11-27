import logging
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import aiosqlite
import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from nod.adapters.fake import FakeTelegram
from nod.app import create_app
from nod.gateway import Hub, RedactTokenFilter, install_log_redaction
from nod.schemas import Card, server_event_adapter
from nod.settings import Settings

T0 = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
START_CMD = {"purpose": "command", "sample_rate": 16000}


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


class FakeIngest:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    async def inject(self, chat: str, text: str | None, voice_fixture: str | None) -> None:
        self.calls.append(("inject", chat, text, voice_fixture))

    async def command(self, text: str) -> None:
        self.calls.append(("command", text))

    async def voice(self, purpose: str, card_id: str | None, pcm: bytes) -> None:
        self.calls.append(("voice", purpose, card_id, pcm))

    async def cancel_voice(self, purpose: str, card_id: str | None) -> None:
        self.calls.append(("cancel_voice", purpose, card_id))


class Env:
    def __init__(self, client: TestClient, hub: Hub, clock: Clock, ingest: FakeIngest) -> None:
        self.client, self.hub, self.clock, self.ingest = client, hub, clock, ingest

    async def add(self) -> Card:
        n = len(await self.hub.queue.active())
        card = Card.model_validate(
            {
                "id": f"01J{n:023d}",
                "version": 1, "status": "pending", "created_at": self.clock(),
                "source": "incoming", "from": "Amal", "gist": "g", "proposal": "Reply",
                "preview": "p",
                "actions": [
                    {"kind": "tg.send_message", "chat_id": "c1", "chat_title": "Amal", "text": "hi"}
                ],
            }
        )  # fmt: skip
        return await self.hub.queue.create(card, self.clock())

    def call(self, fn: Callable[[], Any]) -> Any:
        """Run a coroutine function on the app's event loop."""
        return self.client.portal.call(fn)  # pyright: ignore[reportOptionalMemberAccess]


def _settings(monkeypatch: pytest.MonkeyPatch, mode: str) -> Settings:
    monkeypatch.setenv("NOD_MODE", mode)
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    monkeypatch.setenv("NOD_UNDO_SECONDS", "0")
    return Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.fixture
def make_env(monkeypatch: pytest.MonkeyPatch) -> Generator[Callable[..., Env]]:
    stack: list[TestClient] = []

    def make(mode: str = "live") -> Env:
        clock, ingest = Clock(), FakeIngest()
        app = create_app(_settings(monkeypatch, mode), clock, lambda _h: ingest)
        client = TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000))
        client.__enter__()
        stack.append(client)
        return Env(client, app.state.hub, clock, ingest)

    yield make
    for c in stack:
        c.__exit__(None, None, None)


def recv(ws: WebSocketTestSession, type_: str | None = None) -> dict[str, Any]:
    """Next message (validated against the contract); with type_, skips others (e.g. status)."""
    while True:
        m = ws.receive_json()
        server_event_adapter.validate_python(m)
        if type_ is None or m["type"] == type_:
            return m


def pair(env: Env) -> str:
    c = env.client
    st = c.post("/api/pair/start").json()
    assert c.get(f"/api/pair/{st['pair_id']}").json() == {"status": "waiting"}
    assert c.post("/api/pair/confirm", json={"code": st["code"]}).status_code == 204
    r = c.get(f"/api/pair/{st['pair_id']}").json()
    assert r["status"] == "paired"
    return r["token"]


def decide(ws: WebSocketTestSession, card_id: str, decision: str, version: int) -> None:
    ws.send_json(
        {
            "type": "card.decide",
            "payload": {"card_id": card_id, "decision": decision, "version": version},
        }
    )


def test_hello_first_with_queue(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        m = ws.receive_json()
        assert m["type"] == "hello"
        assert [c["id"] for c in m["payload"]["queue"]] == [card.id]
        assert m["payload"]["status"]["waiting"] == 1
        assert m["payload"]["recent"] == []
        assert m["payload"]["now"].startswith("2026-11-25T10:00:00")
        ws.send_json({"type": "ping", "payload": {}})
        assert recv(ws)["type"] == "pong"
        ws.send_text("garbage")
        assert recv(ws)["payload"]["code"] == "bad_request"


def test_approve_executes_exactly_once(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", card.version)
        decide(ws, card.id, "approve", card.version)  # double approve
        assert recv(ws, "card.update")["payload"]["status"] == "approved"
        assert recv(ws, "card.update")["payload"]["status"] == "approved"  # the duplicate's echo
        assert recv(ws, "card.update")["payload"]["status"] == "executing"
        assert recv(ws, "card.done")["payload"]["summary"] == ["Sent to Amal"]
        ws.send_json({"type": "ping", "payload": {}})
        recv(ws, "pong")  # nothing else (no second execution) arrived before this
    tg = cast(FakeTelegram, env.hub.ports.telegram)
    assert [c[0] for c in tg.calls].count("send_message") == 1
    assert env.call(lambda: env.hub.queue.get(card.id)).status == "done"
    assert env.client.get("/api/status").json()["done_today"] == 1


def test_failure_pushes_card_failed(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    cast(FakeTelegram, env.hub.ports.telegram).fail_on.add("send_message")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", 1)
        assert recv(ws, "card.failed")["payload"]["error"] == "Couldn't send to Amal. Retry?"


def test_stale_and_unknown_ws(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", 7)
        assert recv(ws)["payload"]["code"] == "stale_card"
        assert recv(ws, "card.update")["payload"]["version"] == 1
        decide(ws, "nope", "skip", 1)
        assert recv(ws)["payload"]["code"] == "unknown_card"
    assert cast(FakeTelegram, env.hub.ports.telegram).calls == []


def test_rest_decide_codes(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    a, b = env.call(env.add), env.call(env.add)
    c = env.client
    assert c.post(f"/api/cards/{a.id}/approve", json={"version": 9}).status_code == 409
    assert c.post("/api/cards/zzz/approve", json={"version": 1}).status_code == 404
    assert c.post(f"/api/cards/{a.id}/approve", json={"version": 1}).status_code == 202
    assert c.post(f"/api/cards/{a.id}/approve", json={"version": 1}).status_code == 200
    assert c.post(f"/api/cards/{b.id}/skip", json={"version": 1}).status_code == 200
    assert env.call(lambda: env.hub.queue.get(b.id)).status == "skipped"
    sends = [x for x in cast(FakeTelegram, env.hub.ports.telegram).calls if x[0] == "send_message"]
    assert len(sends) <= 1


def test_expiry_pushes_update(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        env.clock.t = T0 + timedelta(minutes=121)
        env.call(env.hub.expire_once)
        m = recv(ws, "card.update")
        assert m["payload"]["id"] == card.id and m["payload"]["status"] == "expired"
    r = env.client.post(f"/api/cards/{card.id}/approve", json={"version": 1})
    assert r.status_code == 409


def test_queue_clear_and_agent_set(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        ws.send_json({"type": "agent.set", "payload": {"state": "paused"}})
        assert recv(ws, "status")["payload"]["agent"] == "paused"
        ws.send_json({"type": "queue.clear", "payload": {}})
        assert recv(ws, "card.update")["payload"]["status"] == "skipped"


def test_audio_edit_cancel_returns_pending(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        start = {"purpose": "edit", "card_id": card.id, "sample_rate": 16000}
        ws.send_json({"type": "audio.start", "payload": start})
        u = recv(ws, "card.update")["payload"]
        assert (u["status"], u["version"]) == ("thinking", 2)
        ws.send_bytes(b"\x00\x01")
        ws.send_json({"type": "audio.cancel", "payload": {}})
        u = recv(ws, "card.update")["payload"]
        assert (u["status"], u["version"]) == ("pending", 3)
        ws.send_json({"type": "ping", "payload": {}})
        recv(ws, "pong")
    assert ("cancel_voice", "edit", card.id) in env.ingest.calls


def test_audio_end_delegates_pcm(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        ws.send_json({"type": "audio.start", "payload": START_CMD})
        ws.send_bytes(b"ab")
        ws.send_bytes(b"cd")
        ws.send_json({"type": "audio.end", "payload": {}})
        ws.send_json({"type": "ping", "payload": {}})
        recv(ws, "pong")
    assert ("voice", "command", None, b"abcd") in env.ingest.calls


def test_no_ingest_503_and_audio_internal_error(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(_settings(monkeypatch, "replay"))
    with TestClient(app) as c:
        app.state.hub.ingest = None  # replay would otherwise install ReplayIngest
        assert c.post("/api/command", json={"text": "x"}).status_code == 503
        assert c.post("/api/dev/inject", json={"chat": "c", "text": "x"}).status_code == 503
        with c.websocket_connect("/ws") as ws:
            recv(ws, "hello")
            ws.send_json({"type": "audio.start", "payload": START_CMD})
            assert recv(ws)["payload"]["code"] == "internal"


def test_command_and_inject(make_env: Callable[..., Env]) -> None:
    env = make_env("replay")
    assert env.client.post("/api/command", json={"text": "hi"}).status_code == 202
    r = env.client.post("/api/dev/inject", json={"chat": "c", "text": "yo"})
    assert r.status_code == 202
    assert env.client.post("/api/dev/inject", json={"chat": "c"}).status_code == 400
    assert ("inject", "c", "yo", None) in env.ingest.calls
    mock = make_env("mock")
    assert mock.client.post("/api/dev/inject", json={"chat": "c", "text": "y"}).status_code == 404


def test_live_requires_token(make_env: Callable[..., Env]) -> None:
    c = make_env("live").client
    assert c.get("/api/health").status_code == 200
    assert c.get("/pair").status_code == 200
    assert c.get("/api/status").status_code == 401
    assert c.get("/api/status", headers={"Authorization": "Bearer nope"}).status_code == 401
    with c.websocket_connect("/ws") as ws:
        assert ws.receive_json()["payload"]["code"] == "unauthorized"
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401


def test_pairing_cycle_then_ws(make_env: Callable[..., Env]) -> None:
    env = make_env("live")
    token = pair(env)
    c = env.client
    assert c.get("/api/status", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert c.get(f"/api/queue?token={token}").status_code == 200
    with c.websocket_connect(f"/ws?token={token}") as ws:
        assert ws.receive_json()["type"] == "hello"


def test_pair_code_dies_after_failures_and_ttl(make_env: Callable[..., Env]) -> None:
    env = make_env("live")
    c = env.client
    st = c.post("/api/pair/start").json()
    wrong = "000000" if st["code"] != "000000" else "111111"
    for _ in range(5):
        assert c.post("/api/pair/confirm", json={"code": wrong}).status_code == 404
    assert c.post("/api/pair/confirm", json={"code": st["code"]}).status_code == 404
    st = c.post("/api/pair/start").json()
    env.clock.t = T0 + timedelta(minutes=11)
    assert c.post("/api/pair/confirm", json={"code": st["code"]}).status_code == 404
    assert c.get(f"/api/pair/{st['pair_id']}").status_code == 404


def test_pair_start_is_open_through_the_tunnel_but_confirm_is_not(
    make_env: Callable[..., Env],
) -> None:
    """A real phone pairs over the tunnel; only the laptop may confirm (decisions 26.11)."""
    c = make_env("live").client
    h = {"cf-connecting-ip": "203.0.113.7"}
    r = c.post("/api/pair/start", headers=h)
    assert r.status_code == 200
    assert c.post("/api/pair/confirm", headers=h, json={"code": "x"}).status_code == 403


def test_preflight_is_204(make_env: Callable[..., Env]) -> None:
    c = make_env("live").client
    h = {"Origin": "http://x", "Access-Control-Request-Method": "GET"}
    assert c.options("/api/status", headers=h).status_code == 204


def test_access_log_token_redacted() -> None:
    rec = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0,
        '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "GET", "/ws?token=abc&x=1", "1.1", 101), None,
    )  # fmt: skip
    assert RedactTokenFilter().filter(rec)
    out = rec.getMessage()
    assert "abc" not in out and "token=***&x=1" in out


def test_ws_accept_log_token_redacted(caplog: pytest.LogCaptureFixture) -> None:
    install_log_redaction()
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        # the line uvicorn's websockets impl writes on accept
        logging.getLogger("uvicorn.error").info(
            '%s - "WebSocket %s" [accepted]', "127.0.0.1:1", "/ws?token=SECRETTOK"
        )
    assert "SECRETTOK" not in caplog.text and "token=***" in caplog.text


def test_pair_confirm_only_from_backend_host(make_env: Callable[..., Env]) -> None:
    env = make_env("live")
    st = env.client.post("/api/pair/start").json()
    remote = TestClient(env.client.app, client=("192.168.1.50", 50000))
    assert remote.get("/pair").status_code == 403
    assert remote.post("/api/pair/confirm", json={"code": st["code"]}).status_code == 403
    # a web page open in the laptop's browser: loopback peer, but foreign Origin or rebound Host
    evil = {"code": st["code"]}
    c = env.client
    for bad in ({"origin": "http://evil.test"}, {"host": "evil.test:8787"}):
        assert c.post("/api/pair/confirm", json=evil, headers=bad).status_code == 403
    assert c.get(f"/api/pair/{st['pair_id']}").json() == {"status": "waiting"}
    same = {"origin": "http://localhost:8787"}
    assert c.post("/api/pair/confirm", json=evil, headers=same).status_code == 204


def test_hello_recent_after_reconnect(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", card.version)
        recv(ws, "card.done")
    env.clock.t = T0 + timedelta(minutes=9)
    with env.client.websocket_connect("/ws") as ws:
        h = recv(ws, "hello")["payload"]
    assert h["queue"] == []
    assert h["recent"] == [
        {"card_id": card.id, "ok": True, "summary": ["Sent to Amal"], "error": "", "version": 1}
    ]
    assert h["now"].startswith("2026-11-25T10:09:00")
    env.clock.t = T0 + timedelta(minutes=11)  # past NOD_RECENT_RESULT_MINUTES
    with env.client.websocket_connect("/ws") as ws:
        assert recv(ws, "hello")["payload"]["recent"] == []


def test_hello_recent_failed_stays_retryable(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = env.call(env.add)
    env.call(lambda: env.hub.queue.decide(card.id, "approve", card.version, env.clock()))
    env.call(lambda: env.hub.queue.mark_executing(card.id, env.clock()))
    env.call(lambda: env.hub.queue.mark_failed(card.id, env.clock(), "Telegram unavailable", True))
    with env.client.websocket_connect("/ws") as ws:
        r = recv(ws, "hello")["payload"]["recent"]
    assert r == [
        {
            "card_id": card.id,
            "ok": False,
            "summary": [],
            "error": "Telegram unavailable",
            "version": 1,
            "retry": True,
        }
    ]


async def _pair_row(env: Env, pid: str) -> aiosqlite.Row:
    async with env.hub.db._conn.execute("SELECT * FROM pairs WHERE id=?", (pid,)) as cur:  # pyright: ignore[reportPrivateUsage]
        row = await cur.fetchone()
    assert row is not None
    return row


async def _count(env: Env) -> int:
    async with env.hub.db._conn.execute("SELECT COUNT(*) AS n FROM pairs") as cur:  # pyright: ignore[reportPrivateUsage]
        row = await cur.fetchone()
    assert row is not None
    return row["n"]


def test_pair_secret_issued_once(make_env: Callable[..., Env]) -> None:
    env = make_env()
    secret = pair(env)  # polls twice already: waiting, then paired
    pid = env.client.post("/api/pair/start").json()["pair_id"]
    code = env.call(lambda: _pair_row(env, pid))["code"]
    assert env.client.post("/api/pair/confirm", json={"code": code}).status_code == 204
    assert env.client.get(f"/api/pair/{pid}").json()["status"] == "paired"
    assert env.client.get(f"/api/pair/{pid}").status_code == 404  # second read
    with env.client.websocket_connect(f"/ws?token={secret}") as ws:  # still valid in tokens
        assert recv(ws, "hello")


def test_pair_poll_404_after_expiry_and_after_max_fails(make_env: Callable[..., Env]) -> None:
    env = make_env()
    c = env.client
    pid = c.post("/api/pair/start").json()["pair_id"]
    code = env.call(lambda: _pair_row(env, pid))["code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(env.hub.settings.pair_max_fails):
        assert c.post("/api/pair/confirm", json={"code": wrong}).status_code == 404
    assert c.get(f"/api/pair/{pid}").status_code == 404
    pid = c.post("/api/pair/start").json()["pair_id"]
    env.clock.t += timedelta(minutes=env.hub.settings.pair_code_ttl_minutes + 1)
    assert c.get(f"/api/pair/{pid}").status_code == 404


def test_pair_start_evicts_oldest_live_code(make_env: Callable[..., Env]) -> None:
    env = make_env()
    c, cap = env.client, env.hub.settings.pair_max_live_codes
    other = TestClient(c.app, base_url="http://localhost:8787", client=("10.0.0.9", 50001))
    b_id = other.post("/api/pair/start").json()["pair_id"]  # a second address, created first
    ids: list[str] = []
    for _ in range(cap):
        env.clock.t += timedelta(seconds=1)
        r = c.post("/api/pair/start")
        assert r.status_code == 200
        ids.append(r.json()["pair_id"])
    env.clock.t += timedelta(seconds=1)
    assert c.post("/api/pair/start").status_code == 200  # no refusal: the oldest is evicted
    assert c.get(f"/api/pair/{ids[0]}").status_code == 404
    assert all(c.get(f"/api/pair/{i}").status_code == 200 for i in ids[1:])
    assert env.call(lambda: _count(env)) == cap + 1  # A is capped at cap; B's code is untouched
    assert c.get(f"/api/pair/{b_id}").status_code == 200
    env.clock.t += timedelta(minutes=env.hub.settings.pair_code_ttl_minutes + 1)
    assert c.post("/api/pair/start").status_code == 200  # expired rows are pruned
    assert env.call(lambda: _count(env)) == 1


def test_outer_execute_error_fails_the_card(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env("mock")
    card = env.call(env.add)

    async def boom(*_a: Any) -> None:
        raise RuntimeError("db down")

    monkeypatch.setattr(env.hub.queue, "mark_done", boom)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", card.version)
        assert recv(ws, "card.failed")["payload"] == {"card_id": card.id, "error": "Internal error"}
    assert env.call(lambda: env.hub.queue.get(card.id)).status == "failed"


def test_restart_returns_window_cards_to_pending_and_fails_executing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NOD_MODE", "mock")
    monkeypatch.setenv("NOD_DB_PATH", str(tmp_path / "n.sqlite"))
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    monkeypatch.setenv("NOD_UNDO_SECONDS", "0")
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    clock = Clock()
    app1 = create_app(settings, clock)
    with TestClient(app1) as c1:
        env = Env(c1, app1.state.hub, clock, FakeIngest())
        card = env.call(env.add)
        env.call(lambda: env.hub.queue.decide(card.id, "approve", card.version, clock()))
        sent = env.call(env.add)  # this one the executor already had
        env.call(lambda: env.hub.queue.decide(sent.id, "approve", sent.version, clock()))
        env.call(lambda: env.hub.queue.mark_executing(sent.id, clock()))
    app2 = create_app(settings, clock)  # second start on the same database
    with TestClient(app2) as c2:
        tg = cast(FakeTelegram, app2.state.hub.ports.telegram)
        with c2.websocket_connect("/ws") as ws:
            h = recv(ws, "hello")["payload"]
    assert [(c["id"], c["status"], c["version"]) for c in h["queue"]] == [(card.id, "pending", 2)]
    assert h["recent"] == [
        {"card_id": sent.id, "ok": False, "summary": [], "error": "Unknown result", "version": 1}
    ]
    assert tg.calls == []


def test_pair_start_global_ceiling(make_env: Callable[..., Env]) -> None:
    env = make_env()
    env.hub.settings.pair_max_live_codes_total = 3
    clients = [
        TestClient(env.client.app, base_url="http://localhost:8787", client=(f"10.0.1.{i}", 5000))
        for i in range(4)
    ]
    assert [c.post("/api/pair/start").status_code for c in clients] == [200, 200, 200, 503]


def test_access_log_google_callback_code_and_state_redacted() -> None:
    rec = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", "/g/cb?code=SECRETCODE&state=STATE1&error_code=7", "1.1", 302),
        None,
    )  # fmt: skip
    assert RedactTokenFilter().filter(rec)
    out = rec.getMessage()
    assert "SECRETCODE" not in out and "STATE1" not in out and "error_code=7" in out
