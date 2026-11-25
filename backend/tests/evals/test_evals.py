import json
import re
import statistics
import time
from pathlib import Path
from typing import Any

import pytest

from nod.agent.claude import ClaudeRuntime, make_client
from nod.agent.inbox import ChatMessage, InboxAgent, InboxInput, SeriesItem
from nod.agent.runtime import GIST_BUDGET
from nod.agent.triage import triage
from nod.settings import Settings
from tests.test_agent_support import NOW, FakeReader

pytestmark = pytest.mark.evals

CASES: list[dict[str, Any]] = [
    json.loads(p.read_text()) for p in sorted(Path(__file__).parent.glob("*.json"))
]
CYRILLIC = re.compile("[\u0430-\u044f\u0451]", re.IGNORECASE)
APOSTROPHES = dict.fromkeys(map(ord, "\u02bb\u2018\u2019`"), "'")


def _norm(s: str) -> str:
    return s.lower().translate(APOSTROPHES)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
async def test_case(case: dict[str, Any], latencies: dict[str, list[float]]) -> None:
    settings = Settings()  # type: ignore[call-arg]
    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        pytest.skip("ANTHROPIC_API_KEY is not set")
    client = make_client(key)
    inp = InboxInput(
        chat_id="42",
        chat_title=case["chat_title"],
        sender_name=case["sender"],
        items=[SeriesItem(i["kind"], i["text"], i.get("seconds")) for i in case["items"]],
    )
    expect: dict[str, Any] = case["expect"]

    t0 = time.monotonic()
    verdict = await triage(client, settings.triage_model, inp, settings.triage_timeout_seconds)
    latencies["triage"].append(time.monotonic() - t0)
    assert verdict.needs_action is expect["needs_action"], verdict.reason
    if not verdict.needs_action:
        return

    reader = FakeReader(
        [ChatMessage(m["sender"], m["text"], m["from_me"]) for m in case["history"]], case["style"]
    )
    agent = InboxAgent(ClaudeRuntime(client, settings.agent_model), reader, settings, lambda: NOW)
    t0 = time.monotonic()
    draft = await agent.run(inp)
    latencies["agent"].append(time.monotonic() - t0)

    assert draft is not None
    reply = draft.preview
    assert reply and draft.gist and draft.proposal
    assert 0 < len(reply) <= 140
    if case["style"]:  # roadmap 1.3: not longer than the style median x2
        assert len(reply) <= 2 * statistics.median(len(s) for s in case["style"]), reply
    has_cyr = bool(CYRILLIC.search(reply))
    assert has_cyr is (expect["script"] == "cyrillic"), reply
    if "any_of" in expect:
        assert any(w in _norm(reply) for w in expect["any_of"]), reply
    if "reply_points" in expect:  # a recap names all the points or none (never part of a list)
        hit = [any(w in _norm(reply) for w in alts) for alts in expect["reply_points"]]
        assert all(hit) or not any(hit), reply
    if expect.get("no_question"):  # a photo the agent did not see: no question about its content
        assert "?" not in reply, reply
    for alts in expect.get("gist_points", []):
        assert any(w in _norm(draft.gist) for w in alts), draft.gist
    assert len(draft.gist) <= GIST_BUDGET, draft.gist
