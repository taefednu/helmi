import logging
from typing import Any

import pytest

from nod.agent.claude import GIST_RETRY_MIN_SECONDS, ClaudeRuntime
from nod.agent.runtime import GIST_BUDGET, AgentError, Image, Limits, Tool, ToolOutput
from nod.schemas import TgSendMessage
from tests.test_agent_support import FakeClient, conn_error, reply, text, use

LIMITS = Limits(max_iterations=3, timeout_seconds=5)
SECRET = "SECRET-BODY-42"


def _action() -> TgSendMessage:
    return TgSendMessage(kind="tg.send_message", chat_id="1", chat_title="A", text="hi")


async def _peek(args: dict[str, Any]) -> ToolOutput:
    return ToolOutput(f"peeked {SECRET}")


async def _propose(args: dict[str, Any]) -> ToolOutput:
    if args.get("text") == "bad":
        return ToolOutput("rejected")
    return ToolOutput("ok", _action())


PEEK = Tool("peek", "read", "d", {"type": "object"}, _peek)
PROPOSE = Tool("propose", "propose", "d", {"type": "object"}, _propose)


def rt(client: FakeClient) -> ClaudeRuntime:
    return ClaudeRuntime(client, "m")


async def run(client: FakeClient, limits: Limits = LIMITS) -> Any:
    return await rt(client).run(system="S", user="U", tools=[PEEK, PROPOSE], limits=limits)


def test_tool_kinds_are_read_or_propose_only() -> None:
    with pytest.raises(ValueError):
        Tool("send", "write", "d", {}, _peek)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Tool("finish", "read", "d", {}, _peek)


async def test_loop_collects_action_and_finishes() -> None:
    c = FakeClient(
        reply(use("peek", "a"), use("propose", "b", text="yo")),
        reply(use("finish", "c", gist="g", proposal="p")),
    )
    d = await run(c)
    assert d is not None and (d.gist, d.proposal, d.preview) == ("g", "p", "hi")
    # second call carries tool results for both tool_use ids, assistant content kept
    msgs = c.messages.calls[1]["messages"]
    assert [r["tool_use_id"] for r in msgs[2]["content"]] == ["a", "b"]
    # static prefix is cached, variable part only in messages
    assert c.messages.calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert c.messages.calls[0]["messages"][0]["content"] == "U"


async def test_images_go_before_the_text_as_base64_blocks() -> None:
    c = FakeClient(reply(use("finish", gist="g", proposal="p")))
    img = Image("image/jpeg", b"\xff\xd8abc")
    await rt(c).run(system="S", user="U", tools=[PEEK], limits=LIMITS, images=[img])
    content = c.messages.calls[0]["messages"][0]["content"]
    assert content == [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": "/9hhYmM="},
        },
        {"type": "text", "text": "U"},
    ]


async def test_finish_without_actions_is_nothing_to_propose() -> None:
    assert await run(FakeClient(reply(use("finish", gist="g", proposal="p")))) is None


async def test_finish_after_rejected_propose_is_not_accepted() -> None:
    c = FakeClient(
        reply(use("propose", "b", text="bad"), use("finish", "c", gist="g", proposal="p")),
        reply(use("propose", "d", text="ok"), use("finish", "e", gist="g", proposal="p")),
    )
    d = await run(c)
    assert d is not None and len(d.actions) == 1
    results = c.messages.calls[1]["messages"][2]["content"]
    assert results[1]["is_error"] and "not accepted" in results[1]["content"]


async def test_gist_over_budget_goes_back_to_the_model() -> None:
    c = FakeClient(
        reply(
            use("propose", "a", text="ok"),
            use("finish", "b", gist="x" * (GIST_BUDGET + 1), proposal="p"),
        ),
        reply(use("finish", "c", gist="x" * GIST_BUDGET, proposal="p")),
    )
    d = await run(c, Limits(max_iterations=3, timeout_seconds=60))
    assert d is not None and len(d.gist) == GIST_BUDGET and len(c.messages.calls) == 2
    err = c.messages.calls[1]["messages"][2]["content"][1]
    assert err["is_error"] and "deadline" in err["content"]


async def test_last_iteration_accepts_long_gist() -> None:
    long = "x" * (GIST_BUDGET + 1)
    c = FakeClient(
        reply(use("propose", "a", text="ok"), use("finish", "b", gist=long, proposal="p")),
        reply(use("finish", "c", gist=long, proposal="p")),
    )
    d = await run(c, Limits(max_iterations=2, timeout_seconds=5))
    assert d is not None and d.gist == long


async def test_unknown_tool_and_tool_crash_are_reported_to_model() -> None:
    async def boom(args: dict[str, Any]) -> ToolOutput:
        raise RuntimeError(SECRET)

    c = FakeClient(
        reply(use("nope", "a"), use("boom", "b")), reply(use("finish", "c", gist="g", proposal="p"))
    )
    t = Tool("boom", "read", "d", {}, boom)
    assert await rt(c).run(system="S", user="U", tools=[t], limits=LIMITS) is None
    res = c.messages.calls[1]["messages"][2]["content"]
    assert [r["tool_use_id"] for r in res] == ["a", "b"]
    assert SECRET not in str(res)


@pytest.mark.parametrize(
    ("script", "code"),
    [
        ([reply(use("peek"))] * 3, "iteration_limit"),
        ([reply(text("hm"), stop="end_turn")], "no_finish"),
        ([reply(text("no"), stop="refusal")], "refusal"),
        ([reply(text("..."), stop="max_tokens")], "truncated"),
        ([conn_error(), conn_error()], "model_unavailable"),
    ],
)
async def test_failures_are_typed(script: list[Any], code: str) -> None:
    with pytest.raises(AgentError) as e:
        await run(FakeClient(*script))
    assert e.value.code == code


async def test_one_retry_on_network_error() -> None:
    c = FakeClient(conn_error(), reply(use("finish", gist="g", proposal="p")))
    assert await run(c) is None
    assert len(c.messages.calls) == 2


async def test_timeout_covers_whole_loop() -> None:
    import asyncio

    async def slow(args: dict[str, Any]) -> ToolOutput:
        await asyncio.sleep(1)
        return ToolOutput("late")

    c = FakeClient(reply(use("slow")), reply(use("finish", gist="g", proposal="p")))
    with pytest.raises(AgentError) as e:
        await rt(c).run(
            system="S",
            user="U",
            tools=[Tool("slow", "read", "d", {}, slow)],
            limits=Limits(3, 0.05),
        )
    assert e.value.code == "timeout"


async def test_logs_have_no_chat_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    c = FakeClient(reply(use("peek")), reply(use("finish", gist=SECRET, proposal=SECRET)))
    await run(c)
    assert "peek" in caplog.text and SECRET not in caplog.text


async def test_step_hook_gets_tool_step() -> None:
    steps: list[str] = []

    async def hook(s: str) -> None:
        steps.append(s)

    t = Tool("peek", "read", "d", {}, _peek, step="looking")
    c = FakeClient(reply(use("peek")), reply(use("finish", gist="g", proposal="p")))
    await rt(c).run(system="S", user="U", tools=[t], limits=LIMITS, on_step=hook)
    assert steps == ["looking"]


async def test_no_gist_retry_near_the_deadline() -> None:
    long = "x" * (GIST_BUDGET + 1)
    c = FakeClient(
        reply(use("propose", "a", text="ok"), use("finish", "b", gist=long, proposal="p"))
    )
    d = await run(c, Limits(max_iterations=3, timeout_seconds=GIST_RETRY_MIN_SECONDS - 1))
    assert d is not None and d.gist == long and len(c.messages.calls) == 1


async def test_nf5_usage_log_has_agent_model_tokens_and_no_texts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="nod.agent")
    c = FakeClient(reply(use("finish", gist=SECRET, proposal=SECRET)))
    await ClaudeRuntime(c, "m-test").run(
        system=SECRET, user=SECRET, tools=[PROPOSE], limits=LIMITS, agent="errands"
    )
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("model call"))
    assert "agent=errands" in line and "model=m-test" in line
    assert "in=10" in line and "out=5" in line and "ms=" in line
    assert SECRET not in caplog.text


# F15: web search is Anthropic's server tool; offered only when asked, never a write tool
async def test_web_search_tool_is_in_the_request_only_when_enabled() -> None:
    on = FakeClient(reply(use("finish", gist="g", proposal="p")))
    await ClaudeRuntime(on, "m", web_search_max_uses=2).run(
        system="S", user="U", tools=[PROPOSE], limits=LIMITS
    )
    call = on.messages.calls[0]
    ws = [t for t in call["tools"] if t.get("name") == "web_search"]
    assert ws == [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}]
    assert "never put names" in call["system"][0]["text"]  # the privacy rule rides along
    off = FakeClient(reply(use("finish", gist="g", proposal="p")))
    await rt(off).run(system="S", user="U", tools=[PROPOSE], limits=LIMITS)
    assert all(t.get("name") != "web_search" for t in off.messages.calls[0]["tools"])
    assert "web_search" not in off.messages.calls[0]["system"][0]["text"]


async def test_pause_turn_is_sent_back_and_the_loop_goes_on() -> None:
    c = FakeClient(
        reply(text("searching"), stop="pause_turn"),
        reply(use("propose", "b", text="yo"), use("finish", "c", gist="g", proposal="p")),
    )
    d = await ClaudeRuntime(c, "m", web_search_max_uses=1).run(
        system="S", user="U", tools=[PROPOSE], limits=LIMITS
    )
    assert d is not None and d.gist == "g"
    assert c.messages.calls[1]["messages"][-1]["role"] == "assistant"


def test_web_search_enabled_only_in_live_mode() -> None:
    from nod.settings import Settings

    assert Settings(mode="live").web_search_enabled  # type: ignore[call-arg]
    assert not Settings(mode="replay").web_search_enabled  # type: ignore[call-arg]
    assert not Settings(mode="mock").web_search_enabled  # type: ignore[call-arg]
    assert not Settings(mode="live", web_search=False).web_search_enabled  # type: ignore[call-arg]
