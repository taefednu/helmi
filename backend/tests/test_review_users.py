# ruff: noqa: F811
# pyright: reportUnusedImport=false
"""Night-27 review fixes: sockets and files of an erased hub, bot-waiting user + plugin sign-in,
spend rows, mid-sign-in purge. Same live-on-fakes world as test_plugin_signin."""

from datetime import timedelta
from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect

from nod.db import OWNER_ID
from tests.test_plugin_signin import OWNER_TG, World, make, sessions_of  # noqa: F401


def _later(w: World) -> None:
    w.clock.t += timedelta(minutes=61)  # type: ignore[attr-defined]


def test_merge_closes_the_zombie_socket(make: Any) -> None:
    w: World = make(account=OWNER_TG)
    w.run(w.users.hub, OWNER_ID)
    token = w.signin()
    uid = w.user_of(token)
    assert uid is not None
    with w.c.websocket_connect(f"/ws?token={token}") as ws:
        assert ws.receive_json()["type"] == "hello"
        zombie = w.run(w.users.hub, uid)
        w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
        w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
        assert w.user_of(token) == OWNER_ID
        assert not zombie._clients  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(WebSocketDisconnect) as e:
            ws.send_json({"type": "ping", "payload": {}})
            ws.receive_json()
        assert e.value.code == 1000  # plain close: the plugin reconnects with the same token


def test_purge_tells_the_socket_unauthorized(make: Any) -> None:
    w: World = make(plugin_pending_ttl_min=60)
    old = w.signin()
    with w.c.websocket_connect(f"/ws?token={old}") as ws:
        assert ws.receive_json()["type"] == "hello"
        _later(w)
        w.signin()
        ev = ws.receive_json()
        assert (ev["type"], ev["payload"]["code"]) == ("error", "unauthorized")
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401


def test_purge_removes_files_of_a_user_without_hub(make: Any) -> None:
    w: World = make(plugin_pending_ttl_min=60)
    old = w.signin()
    uid = w.user_of(old)
    assert uid is not None
    session = sessions_of(w)[uid]
    google = session.with_name(f"google_token_{uid}.json")
    google.write_text("{}")
    w.users._hubs.pop(uid)  # pyright: ignore[reportPrivateUsage]  # a restart: no hub loaded
    _later(w)
    w.signin()
    assert w.user_of(old) is None
    assert not session.exists() and not google.exists()


def test_merge_removes_google_token(make: Any) -> None:
    w: World = make(account=OWNER_TG)
    w.run(w.users.hub, OWNER_ID)
    token = w.signin()
    uid = w.user_of(token)
    assert uid is not None
    google = w.run(w.users.hub, uid).settings.google_token_path
    google.parent.mkdir(parents=True, exist_ok=True)
    google.write_text("{}")
    w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
    w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
    assert w.user_of(token) == OWNER_ID
    assert not google.exists()


def test_bot_waiting_user_then_plugin_signin(make: Any) -> None:
    w: World = make(account=555)
    bot_uid = w.run(w.users.create_pending, 555, 9001)  # /start to the bot came first
    uid = w.user_of(w.signin())
    assert uid is not None
    w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
    r = w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
    assert r.status_code == 204
    users = {u.id: u for u in w.rows()}
    assert bot_uid not in users
    assert (users[uid].tg_user_id, users[uid].bot_chat_id, users[uid].pending) == (555, 9001, False)


def test_erase_keeps_spend(make: Any) -> None:
    w: World = make(plugin_pending_ttl_min=60)
    uid = w.user_of(w.signin())

    async def spend() -> None:
        c = w.users._conn  # pyright: ignore[reportPrivateUsage]
        day = w.users._now().date().isoformat()  # pyright: ignore[reportPrivateUsage]
        await c.execute("INSERT INTO spend (user_id, day, tokens) VALUES (?,?,?)", (uid, day, 7))
        await c.commit()

    w.run(spend)
    before = w.run(w.users.spent_today)
    _later(w)
    w.signin()
    assert w.run(w.users.spent_today) == before


def test_purge_skips_a_user_who_is_typing_the_code(make: Any) -> None:
    w: World = make(plugin_pending_ttl_min=60)
    tok = w.signin()
    uid = w.user_of(tok)
    assert uid is not None
    assert w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"}).status_code == 204
    _later(w)
    w.signin()
    assert w.user_of(tok) == uid


def test_mid_signin_is_spared_only_for_the_grace(make: Any) -> None:
    w: World = make(plugin_pending_ttl_min=60, plugin_pending_grace_min=15)
    tok = w.signin()
    uid = w.user_of(tok)
    assert uid is not None
    assert w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"}).status_code == 204
    w.clock.t += timedelta(minutes=70)  # type: ignore[attr-defined]  # past TTL, inside grace
    w.signin()
    assert w.user_of(tok) == uid
    w.clock.t += timedelta(minutes=10)  # type: ignore[attr-defined]  # 80 > 60 + 15
    w.signin()
    assert w.user_of(tok) is None


def test_send_code_is_limited_per_user(make: Any) -> None:
    w: World = make(plugin_send_code_per_user=2)
    uid = w.user_of(w.signin())
    assert uid is not None
    codes = [w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"}) for _ in range(3)]
    assert [r.status_code for r in codes] == [204, 204, 429]


def test_send_code_is_limited_per_minute_over_all(make: Any) -> None:
    w: World = make(plugin_send_code_per_minute=2)
    ids = [w.user_of(w.signin()) for _ in range(3)]
    got = [
        w.post(u, "/m/api/telegram/phone", {"phone": "+10000000002"}).status_code
        for u in ids
        if u is not None
    ]
    assert got == [204, 204, 429]


def test_waiting_plugin_user_cannot_call_the_model(make: Any) -> None:
    w: World = make(account=555)
    uid = w.user_of(w.signin())
    assert uid is not None
    paths = ("/m/api/agents/draft", "/m/api/agents/factory/start", "/m/api/agents/factory/trial")
    for path in paths:
        assert w.post(uid, path, {"text": "x"}).status_code == 403, path
    w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
    w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
    for path in paths[:2]:  # signed in: past the gate (the model is off in the test)
        assert w.post(uid, path, {"text": "x"}).status_code != 403, path


def test_credential_wins_over_the_laptop(make: Any) -> None:
    from fastapi import Depends, Request

    from nod.phone import require_local_or_phone

    w: World = make(account=555)

    async def who(request: Request) -> str:
        return str(request.state.hub.user_id)

    w.c.app.add_api_route("/_who", who, dependencies=[Depends(require_local_or_phone)])  # type: ignore[attr-defined]
    uid = w.user_of(w.signin())
    assert uid is not None
    assert w.c.get("/_who").text == f'"{OWNER_ID}"'  # no credential: the laptop is the owner's
    assert w.c.get("/_who", headers=w.cookie(uid)).text == f'"{uid}"'  # a session: that user's


async def test_account_label_does_not_hang(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from nod import phone

    async def stuck() -> tuple[str, list[str]]:
        await asyncio.sleep(30)
        return "", []

    orig = asyncio.timeout
    monkeypatch.setattr(phone.asyncio, "timeout", lambda _s: orig(0.01))  # pyright: ignore
    client = SimpleNamespace(my_profile=stuck)
    hub = SimpleNamespace(user_id="u1", link=SimpleNamespace(connected=True, client=client))
    assert await phone.account_label(hub) == "u1"  # type: ignore[arg-type]
