import json

import pytest

from nod.agent.runtime import AgentError
from nod.agent.triage import triage
from tests.test_agent_support import FakeClient, reply, series, text


def verdict(needs: bool, kind: str = "question") -> object:
    return text(json.dumps({"needs_action": needs, "reason": "r", "kind": kind}))


@pytest.mark.parametrize(
    ("msg", "needs", "kind"),
    [
        ("meet Thursday at 3?", True, "scheduling"),
        ("спасибо!", False, "fyi"),
        ("🎉 WIN a free iPhone, click here", False, "spam"),
    ],
)
async def test_triage_returns_model_verdict(msg: str, needs: bool, kind: str) -> None:
    c = FakeClient(reply(verdict(needs, kind), stop="end_turn"))
    r = await triage(c, "haiku", series(msg), 5)
    assert (r.needs_action, r.kind) == (needs, kind)
    call = c.messages.calls[0]
    assert call["model"] == "haiku"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert msg in call["messages"][0]["content"]  # series is data in the variable tail
    assert msg not in str(call["system"])


@pytest.mark.parametrize(
    ("msg", "code"),
    [
        (reply(text("not json"), stop="end_turn"), "bad_output"),
        (reply(text('{"needs_action": true}'), stop="end_turn"), "bad_output"),
        (reply(text(""), stop="refusal"), "refusal"),
    ],
)
async def test_triage_failures_are_typed(msg: object, code: str) -> None:
    with pytest.raises(AgentError) as e:
        await triage(FakeClient(msg), "haiku", series("hi"), 5)  # type: ignore[arg-type]
    assert e.value.code == code
