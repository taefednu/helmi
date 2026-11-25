import json
from pathlib import Path
from typing import Any, cast

import pytest

from nod.schemas import (
    PREVIEW_MAX,
    Card,
    DecideRequest,
    PairConfirmRequest,
    PairStart,
    Status,
    client_event_adapter,
    pair_status_adapter,
    server_event_adapter,
)

FIXTURES = Path(__file__).resolve().parents[2] / "docs" / "product" / "fixtures"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_card() -> None:
    raw = load("card.json")
    card = Card.model_validate(raw)
    assert card.from_ == raw["from"]
    assert card.has_photo is True and raw["has_photo"] is True
    assert card.parts == raw["parts"] == 3
    assert card.incoming == raw["incoming"]
    assert card.model_dump(by_alias=True, mode="json", exclude_none=True)["from"] == raw["from"]


def test_preview_takes_4096_and_rejects_4097() -> None:
    raw = load("card.json")
    assert PREVIEW_MAX == 4096
    assert len(Card.model_validate({**raw, "preview": "я" * 4096}).preview) == 4096
    with pytest.raises(ValueError):
        Card.model_validate({**raw, "preview": "я" * 4097})


def test_preview_is_counted_in_utf16_units_like_zod() -> None:
    raw = load("card.json")
    Card.model_validate({**raw, "preview": "x" * 4096})
    with pytest.raises(ValueError):
        Card.model_validate({**raw, "preview": "😀" * 2100})  # 2100 code points, 4200 units


def test_card_thinking() -> None:
    card = Card.model_validate(load("card-thinking.json"))
    assert card.status == "thinking"
    assert card.gist == "" and card.actions == []


def test_card_catch_up() -> None:
    card = Card.model_validate(load("card-catch-up.json"))
    assert card.source == "catch_up" and card.status == "pending" and card.actions == []


def test_rest_bodies() -> None:
    r = load("rest.json")
    PairStart.model_validate(r["pair_start"])
    PairConfirmRequest.model_validate(r["pair_confirm_request"])
    assert pair_status_adapter.validate_python(r["pair_waiting"]).status == "waiting"
    assert pair_status_adapter.validate_python(r["pair_paired"]).status == "paired"
    DecideRequest.model_validate(r["decide_request"])
    Card.model_validate(r["stale_response"])


def test_status() -> None:
    Status.model_validate(load("status.json"))


_EVENTS = cast("list[dict[str, Any]]", load("ws-events.json"))
_CLIENT_TYPES = {
    "card.decide",
    "card.look",
    "audio.start",
    "audio.end",
    "audio.cancel",
    "agent.set",
    "queue.clear",
    "ping",
}


@pytest.mark.parametrize("event", _EVENTS, ids=[e["type"] for e in _EVENTS])
def test_ws_event(event: dict[str, Any]) -> None:
    adapter = client_event_adapter if event["type"] in _CLIENT_TYPES else server_event_adapter
    parsed = adapter.validate_python(event)
    assert parsed.type == event["type"]
