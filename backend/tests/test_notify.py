"""Tz-v2 F3: Helmi bot notifications. Fake outbox and clock: no network, no sleeping."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from nod.notify import TEXT_MAX, Notifier, notice
from nod.schemas import Card, Item
from nod.settings import Settings
from tests.test_gateway import Env, make_env  # noqa: F401  # pyright: ignore[reportUnusedImport]

T0 = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


class Outbox:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.edits: list[tuple[int, str]] = []

    async def send(self, text: str) -> int | None:
        self.sent.append(text)
        return 7

    async def edit(self, message_id: int, text: str) -> bool:
        self.edits.append((message_id, text))
        return True


def card(n: int = 1, source: str = "incoming", status: str = "pending", gist: str = "g") -> Card:
    return Card.model_validate(
        {
            "id": f"01J{n:023d}", "version": 1, "status": status, "created_at": T0,
            "source": source, "from": "Amal", "gist": gist, "proposal": "Reply", "preview": "p",
            "actions": [{"kind": "tg.send_message", "chat_id": "c", "chat_title": "A",
                         "text": "x"}],
        }
    )  # fmt: skip


def make(
    lang: str = "en", opened: bool = False
) -> tuple[Notifier, Outbox, list[datetime], dict[str, bool]]:
    box, clock, state = Outbox(), [T0], {"open": opened}
    s = Settings.model_validate({"NOD_LANG": lang})
    return Notifier(box, s, lambda: clock[0], lambda: state["open"]), box, clock, state


async def test_f3_1_new_card_while_closed_sends_at_once() -> None:
    n, box, _, _ = make()
    await n.card_new(card())
    assert len(box.sent) == 1 and box.edits == []


async def test_f3_2_three_cards_in_two_minutes_stay_one_message() -> None:
    n, box, clock, _ = make("ru")
    await n.card_new(card(1))
    clock[0] = T0 + timedelta(seconds=40)
    await n.card_new(card(2))
    clock[0] = T0 + timedelta(seconds=110)
    await n.card_new(card(3))
    assert len(box.sent) == 1
    assert box.edits == [(7, box.sent[0] + ". Ещё 1 ждут"), (7, box.sent[0] + ". Ещё 2 ждут")]
    clock[0] = T0 + timedelta(seconds=130)  # the window is over: a fresh message
    await n.card_new(card(4))
    assert len(box.sent) == 2


def pair_token(app: Env) -> str:
    c = app.client
    st = c.post("/api/pair/start").json()
    c.post("/api/pair/confirm", json={"code": st["code"]})
    return str(c.get(f"/api/pair/{st['pair_id']}").json()["token"])


async def test_f3_3_quiet_while_helmi_is_open() -> None:
    n, box, _, state = make(opened=True)
    await n.card_new(card())
    assert box.sent == []
    state["open"] = False
    await n.card_new(card(2))
    assert len(box.sent) == 1


def test_f3_3_gateway_tracks_client_state_per_connection(make_env: Callable[..., Env]) -> None:  # noqa: F811
    app = make_env("live")
    tok = pair_token(app)
    assert not app.hub.glasses_open()
    with app.client.websocket_connect(f"/ws?token={tok}") as ws:
        ws.receive_json()  # hello
        assert not app.hub.glasses_open()  # nothing said yet: not open
        ws.send_json({"type": "client.state", "payload": {"foreground": True}})
        ws.send_json({"type": "ping", "payload": {}})
        while ws.receive_json()["type"] != "pong":
            pass
        assert app.hub.glasses_open()
    assert not app.hub.glasses_open()  # a closed socket is not open


async def test_f3_4_only_pending_incoming_or_proactive_notify() -> None:
    n, box, _, _ = make()
    for src in ("command", "catch_up"):
        await n.card_new(card(source=src))
    await n.card_new(card(status="skipped"))
    assert box.sent == []
    await n.card_new(card(source="proactive"))
    assert len(box.sent) == 1


async def test_f3_5_text_has_who_gist_ready_within_80_chars_in_both_languages() -> None:
    for lang, tail in (("en", "reply ready"), ("ru", "ответ готов")):
        n, box, _, _ = make(lang)
        await n.card_new(card(gist="Хочет встретиться завтра вечером " * 2))
        text = box.sent[0]
        assert text.startswith("Amal: ") and text.endswith(tail) and len(text) <= TEXT_MAX
    assert len(notice("ru", "Amal", "я" * 90, more=12)) <= TEXT_MAX


async def test_f3_5_no_message_text_in_logs(caplog: Any) -> None:
    n, _, _, _ = make()
    await n.card_new(card(gist="secret-gist"))
    assert "secret-gist" not in caplog.text


def errand(state: str = "needs_you", with_: str | None = "Amal") -> Item:
    return Item.model_validate(
        {
            "id": f"01K{1:023d}", "agent_id": "errands", "title": "Meet Amal", "with": with_,
            "line": "Friday 18:00 ok?", "state": state, "was": "", "now": "", "updated_at": T0,
        }
    )  # fmt: skip


async def test_f3_errands_item_needs_you_notifies_in_both_languages() -> None:
    for lang, tail in (("en", "needs your ok"), ("ru", "нужно твоё ок")):
        n, box, _, _ = make(lang)
        await n.item_needs_you(errand())
        assert box.sent == [f"Amal: Friday 18:00 ok? — {tail}"] and len(box.sent[0]) <= TEXT_MAX


async def test_f3_errands_card_does_not_notify_twice() -> None:
    n, box, _, _ = make()
    c = card().model_copy(update={"agent_id": "errands"})
    await n.card_new(c)  # the item path speaks for errand cards
    assert box.sent == []


async def test_f3_errands_batch_with_inbox_and_quiet_when_open() -> None:
    n, box, _, _ = make("ru")
    await n.card_new(card())
    await n.item_needs_you(errand())
    assert len(box.sent) == 1 and box.edits == [(7, box.sent[0] + ". Ещё 1 ждут")]
    n, box, _, _ = make(opened=True)
    await n.item_needs_you(errand())
    assert box.sent == []


async def test_f3_errands_hub_notifies_only_on_entering_needs_you(
    make_env: Callable[..., Env],  # noqa: F811
) -> None:
    app = make_env("live")
    seen: list[str] = []

    async def spy(item: Item) -> None:
        seen.append(item.state)

    app.hub.notify_item = spy
    await app.hub.item_put(errand("working"))
    await app.hub.item_put(errand())
    await app.hub.item_put(errand().model_copy(update={"ask": "again"}))
    await asyncio.sleep(0)
    assert seen == ["needs_you"]
