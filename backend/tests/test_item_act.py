"""T11: the short act label of an item (S7 menu): set by the errands agent, capped at 24."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nod.schemas import Item
from tests.test_agent_errands import agent, finish, inp
from tests.test_agent_support import FakeClient, reply, use

ITEM = {
    "id": "i", "agent_id": "errands", "title": "t", "line": "l", "state": "needs_you",
    "was": "w", "now": "n", "updated_at": datetime(2026, 11, 28, tzinfo=UTC),
}  # fmt: skip


async def test_saturday_errand_returns_a_short_act() -> None:
    c = FakeClient(
        reply(use("update_item", "u", ask="Offer 16:30 and add it to the calendar?",
                  act="Offer 16:30", state="needs_you"), finish())
    )  # fmt: skip
    out = await agent(c).run(inp())
    assert out.patch["act"] == "Offer 16:30" and len(out.patch["act"]) <= 24


async def test_agent_rejects_a_25_char_act() -> None:
    c = FakeClient(reply(use("update_item", "u", act="x" * 25)), reply(finish()))
    out = await agent(c).run(inp())
    assert "act" not in out.patch
    assert "too long" in c.messages.calls[1]["messages"][2]["content"][0]["content"]


def test_item_schema_caps_act_at_24() -> None:
    assert Item.model_validate({**ITEM, "act": "x" * 24}).act == "x" * 24
    with pytest.raises(ValidationError):
        Item.model_validate({**ITEM, "act": "x" * 25})
