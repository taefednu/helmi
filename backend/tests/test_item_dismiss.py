"""CP4: «Понял» on a note item (call_user): done, the tile counter drops, nothing is sent."""

import json
from collections.abc import Callable
from typing import Any

from nod.gateway import Conn
from nod.schemas import Item, client_event_adapter
from tests.test_errands import FakeWs
from tests.test_gateway import Env, make_env  # noqa: F401  # pyright: ignore[reportUnusedImport]
from tests.test_notify import errand


async def dismiss(env: Env, ws: FakeWs, item_id: str) -> None:
    ev = client_event_adapter.validate_json(
        json.dumps({"type": "item.dismiss", "payload": {"item_id": item_id}})
    )
    await env.hub._handle(Conn(ws), ev.type, ev.payload)  # type: ignore[arg-type]  # pyright: ignore


def needs(frame: dict[str, Any]) -> int:
    return next(t["needs_you"] for t in frame["payload"]["agents"] if t["id"] == "inbox")


async def test_dismissing_a_note_closes_it_and_drops_the_tile_counter(
    make_env: Callable[..., Env],  # noqa: F811
) -> None:
    env = make_env("live")
    hub, ws = env.hub, FakeWs()
    hub._clients.add(Conn(ws))  # type: ignore[arg-type]  # pyright: ignore
    seen: list[str] = []

    async def spy(item: Item) -> None:
        seen.append(item.state)

    hub.notify_item = spy
    note = errand().model_copy(update={"agent_id": "inbox"})  # a note of an agent, not an errand
    await hub.item_put(note)
    await dismiss(env, ws, note.id)
    done = await hub.items.get(note.id)
    assert done is not None and done.state == "done"
    tiles = [f for f in ws.frames if f["type"] == "agents"]
    assert [needs(f) for f in tiles] == [1, 0]
    assert any(f["type"] == "item.upsert" and f["payload"]["state"] == "done" for f in ws.frames)
    assert seen == ["needs_you"]  # no second bot message


async def test_dismiss_refuses_unknown_items_and_ones_with_a_question_or_card(
    make_env: Callable[..., Env],  # noqa: F811
) -> None:
    env = make_env("live")
    ws = FakeWs()
    await dismiss(env, ws, "nope")
    assert ws.frames[-1]["payload"]["code"] == "unknown_item"
    for extra in ({"ask": "Remind?"}, {"card_id": "c1"}, {}):  # {}: an errand, it lives on
        it = errand().model_copy(update=extra)
        await env.hub.item_put(it)
        await dismiss(env, ws, it.id)
        assert ws.frames[-1]["payload"]["code"] == "bad_request"
        assert (await env.hub.items.get(it.id)).state == "needs_you"  # type: ignore[union-attr]
