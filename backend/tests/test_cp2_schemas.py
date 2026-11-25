"""CP2 contract (api-contract.md «v2 CP2»): Item, AgentTile, Receipt and the new WS payloads."""

from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from nod.schemas import (
    AgentTile,
    AudioStartPayload,
    Card,
    HelloPayload,
    Item,
    Receipt,
    client_event_adapter,
    server_event_adapter,
)
from tests.test_fixtures import load


def test_item_fixture_roundtrips_with_alias() -> None:
    raw = load("item.json")
    items = TypeAdapter(list[Item]).validate_python(raw)
    assert [i.with_ for i in items] == ["Alina", "Client X", "Amal"]
    assert items[0].model_dump(mode="json", by_alias=True, exclude_none=True)["with"] == "Alina"
    assert items[2].receipt_id == raw[2]["receipt_id"]


def test_item_limits_and_state() -> None:
    raw = load("item.json")[0]
    with pytest.raises(ValidationError):
        Item.model_validate({**raw, "title": "x" * 47})
    with pytest.raises(ValidationError):
        Item.model_validate({**raw, "state": "bogus"})


def test_agent_tiles_and_receipt_fixtures() -> None:
    tiles = TypeAdapter(list[AgentTile]).validate_python(load("agent-tiles.json"))
    assert [t.paused for t in tiles] == [None, None, True]
    r = Receipt.model_validate(load("receipt.json"))
    assert r.kind == "tg.message" and r.read is True
    with pytest.raises(ValidationError):
        Receipt.model_validate({**load("receipt.json"), "text": "я" * 4097})


def test_card_agent_id_optional() -> None:
    raw = load("card.json")
    assert Card.model_validate(raw).agent_id is None
    assert Card.model_validate({**raw, "agent_id": "errands"}).agent_id == "errands"


def test_hello_defaults_empty() -> None:
    hello = next(e for e in load("ws-events.json") if e["type"] == "hello")
    h = HelloPayload.model_validate(hello["payload"])
    assert h.agents == [] and h.items == []


def _ev(type_: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"type": type_, "payload": payload}


def test_new_server_events() -> None:
    server_event_adapter.validate_python(_ev("agents", {"agents": load("agent-tiles.json")}))
    server_event_adapter.validate_python(_ev("item.upsert", load("item.json")[0]))
    server_event_adapter.validate_python(
        _ev("card.done", {"card_id": "c", "summary": [], "receipt_id": "r"})
    )
    server_event_adapter.validate_python(
        _ev("card.failed", {"card_id": "c", "error": "x", "retry": True})
    )


def test_new_client_messages() -> None:
    client_event_adapter.validate_python(_ev("client.state", {"foreground": True}))
    client_event_adapter.validate_python(
        _ev("card.decide", {"card_id": "c", "decision": "retry", "version": 1})
    )
    a = client_event_adapter.validate_python(
        _ev(
            "audio.start",
            {"purpose": "agent", "agent_id": "errands", "item_id": "i", "sample_rate": 16000},
        )
    )
    assert isinstance(a.payload, AudioStartPayload) and a.payload.agent_id == "errands"
