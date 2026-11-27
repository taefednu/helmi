"""CP2 C2: receipts with message/event ids, failed + retry, GET /api/receipts. No network."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from nod import executor
from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.db import OWNER_ID, UserDb, open_db
from nod.executor import Ports, execute
from nod.items import ReceiptStore
from nod.schemas import Card
from tests.test_executor import EVENT, REPLY, SECRET, make
from tests.test_gateway import Env, decide, pair, recv
from tests.test_gateway import make_env as make_env  # fixture re-export

PHRASE = "Couldn't send to Amal. Retry?"


def _sends(tg: FakeTelegram) -> int:
    return [c[0] for c in tg.calls].count("send_message")


async def _store() -> ReceiptStore:
    return ReceiptStore(UserDb(await open_db(":memory:"), OWNER_ID))


async def _all(store: ReceiptStore) -> list[str]:
    async with store._db._conn.execute("SELECT id FROM receipts ORDER BY rowid") as cur:  # pyright: ignore[reportPrivateUsage]
        return [r["id"] for r in await cur.fetchall()]


# tz: F4-3
async def test_f4_3_receipt_has_message_id() -> None:
    store = await _store()
    at = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)
    r = await execute(make([REPLY, EVENT]), Ports(FakeTelegram(), FakeCalendar()), store, at)
    assert r.ok and r.receipt_id is not None
    ids = await _all(store)
    assert r.receipt_id == ids[0]  # the primary one is the first action
    first, second = [await store.get(i) for i in ids]
    assert first is not None and second is not None
    assert (first.kind, first.target, first.text, first.ref, first.at) == (
        "tg.message", "Amal", SECRET, "1", at,
    )  # fmt: skip
    assert (second.kind, second.text, second.ref) == ("cal.event", "Sync", "evt-1")
    assert first.card_id == second.card_id == "01C"


async def test_failed_send_makes_no_receipt() -> None:
    store = await _store()
    p = Ports(FakeTelegram(fail_on={"send_message"}), FakeCalendar())
    r = await execute(make([REPLY]), p, store)
    assert not r.ok and r.receipt_id is None and await _all(store) == []


# tz: F4-4
async def test_f4_4_adapter_error_failed_with_retry_phrase() -> None:
    r = await execute(make([REPLY]), Ports(FakeTelegram(fail_on={"send_message"}), FakeCalendar()))
    assert (r.ok, r.error, r.retry) == (False, PHRASE, True)


async def test_phrase_ru_and_long_title_fit_the_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(executor.get_settings(), "ui_lang", "ru")
    p = Ports(FakeTelegram(fail_on={"send_message"}), FakeCalendar())
    assert (await execute(make([REPLY]), p)).error == "Не получилось отправить Amal. Повторить?"  # noqa: RUF001
    long = {**REPLY, "chat_title": "Amal Karimova-Yusupova-Bek"}
    err = (await execute(make([long]), p)).error
    assert len(err) <= 80 and "Amal Karimova-Yusupova-…" in err and err.endswith("…. Повторить?")


async def test_policy_refusal_and_partial_are_not_retryable() -> None:
    r = await execute(make([REPLY]), Ports(FakeTelegram(allowed=False), FakeCalendar()))
    assert (r.error, r.retry) == ("Chat not allowed", False)
    cal = FakeCalendar({"create_event"})
    r = await execute(make([REPLY, EVENT]), Ports(FakeTelegram(), cal))
    assert not r.ok and r.partial == ["tg.send_message"] and r.retry is False
    assert (await execute(make([EVENT]), Ports(FakeTelegram(), cal))).retry is True


def _failing_card(env: Env) -> Card:
    cast(FakeTelegram, env.hub.ports.telegram).fail_on.add("send_message")
    return env.call(env.add)


def test_card_failed_carries_retry_and_phrase(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = _failing_card(env)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", 1)
        assert recv(ws, "card.failed")["payload"] == {
            "card_id": card.id, "error": PHRASE, "retry": True,
        }  # fmt: skip


def test_retry_goes_through_the_window_and_sends_the_same_text(
    make_env: Callable[..., Env],
) -> None:
    env = make_env("mock")
    card = _failing_card(env)
    tg = cast(FakeTelegram, env.hub.ports.telegram)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", 1)
        recv(ws, "card.failed")
        tg.fail_on.clear()
        decide(ws, card.id, "retry", 1)
        upd = recv(ws, "card.update")["payload"]
        assert (upd["status"], upd["version"]) == ("approved", 2)
        assert recv(ws, "card.done")["payload"]["receipt_id"]
    assert _sends(tg) == 2  # the failed try + the retry
    assert tg.calls[-1][1][1] == "hi"


# tz: INV-3
def test_retry_executes_once(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    card = _failing_card(env)
    tg = cast(FakeTelegram, env.hub.ports.telegram)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", 1)
        recv(ws, "card.failed")
    tg.fail_on.clear()

    async def go() -> list[str]:
        outs = await asyncio.gather(*(env.hub.decide(card.id, "retry", 1) for _ in range(5)))
        await env.hub.run_due()
        await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
        return sorted(o.outcome for o in outs)

    assert env.call(go) == ["applied", "stale", "stale", "stale", "stale"]
    assert _sends(tg) == 2
    assert env.call(lambda: env.hub.queue.get(card.id)).status == "done"


def test_retry_refused_when_not_retryable(make_env: Callable[..., Env]) -> None:
    env = make_env("mock")
    tg = cast(FakeTelegram, env.hub.ports.telegram)
    tg.allowed = False
    card = env.call(env.add)
    with env.client.websocket_connect("/ws") as ws:
        recv(ws, "hello")
        decide(ws, card.id, "approve", 1)
        assert recv(ws, "card.failed")["payload"] == {
            "card_id": card.id,
            "error": "Chat not allowed",
        }
        decide(ws, card.id, "retry", 1)
        ws.send_json({"type": "ping", "payload": {}})
        recv(ws, "pong")
    assert env.call(lambda: env.hub.queue.get(card.id)).status == "failed"
    assert _sends(tg) == 0


def test_receipts_rest_needs_auth(make_env: Callable[..., Env]) -> None:
    env = make_env("live")
    c = env.client
    store = env.hub.receipts
    res = env.call(lambda: execute(make([REPLY]), Ports(FakeTelegram(), FakeCalendar()), store))
    rid = res.receipt_id
    assert c.get(f"/api/receipts/{rid}").status_code == 401
    hdr = {"Authorization": f"Bearer {pair(env)}"}
    ok = c.get(f"/api/receipts/{rid}", headers=hdr)
    body: dict[str, Any] = ok.json()
    assert ok.status_code == 200
    assert (body["ref"], body["card_id"], body["kind"]) == ("1", "01C", "tg.message")
    assert c.get("/api/receipts/nope", headers=hdr).status_code == 404


async def test_long_link_text_still_gets_a_receipt() -> None:
    store = await _store()
    link = {
        "kind": "tg.send_link", "chat_id": "1", "chat_title": "Amal",
        "url": "https://example.com/a", "text": "x" * 4090,
    }  # fmt: skip
    r = await execute(make([link]), Ports(FakeTelegram(), FakeCalendar()), store)
    assert r.ok and r.receipt_id is not None
    got = await store.get(r.receipt_id)
    assert got is not None and got.text.endswith("https://example.com/a")
