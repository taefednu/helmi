"""Anthropic Messages API engine: tool-use loop (ClaudeRuntime) and a retrying call helper."""

import asyncio
import base64
import logging
import time
from collections.abc import Sequence
from typing import Any, Protocol

import anthropic
from anthropic.types import Message

from nod.agent.runtime import (
    FINISH_TOOL,
    GIST_BUDGET,
    PROPOSAL_BUDGET,
    AgentError,
    Draft,
    Image,
    Limits,
    StepHook,
    Tool,
    ToolOutput,
)
from nod.schemas import Action

log = logging.getLogger("nod.agent")

# Output budget per call (tokens); a draft is a few lines, so these are small on purpose.
AGENT_MAX_TOKENS = 1024
# Less time left than this: take an over-budget gist as is (display cuts it) instead of a retry
# that would end in card.failed "timeout".
GIST_RETRY_MIN_SECONDS = 5
# Anthropic's server-side web search (anthropic.types.WebSearchTool20250305Param). Not a Tool:
# the API runs it itself, so it is read-only for us and no result ever comes through tool.run.
WEB_SEARCH_TYPE = "web_search_20250305"
WEB_SEARCH_RULE = (
    "\n\nWeb search: you have a web_search tool. Use it only for public facts that you cannot "
    "know (a fact, a date, a price). The query must be general: never put names, phone numbers, "
    "usernames or any private detail from the conversation into it."
)
FINISH_SPEC: dict[str, Any] = {
    "name": FINISH_TOOL,
    "description": (
        "Finish. Call it once, in the same turn as propose_reply (or alone when there is "
        "nothing to propose). gist: what the incoming message is about, short. proposal: your "
        "suggestion as a verb phrase, short (e.g. 'Reply: yes'). Both in the interface language "
        "named in the system prompt. translation and reply_translation: only when the system "
        "prompt says translation is needed."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "gist": {"type": "string"},
            "proposal": {"type": "string"},
            "translation": {"type": "string"},
            "reply_translation": {"type": "string"},
        },
        "required": ["gist", "proposal"],
    },
}


class _Messages(Protocol):
    async def create(self, **kwargs: Any) -> Message: ...


class ModelClient(Protocol):
    """The part of `anthropic.AsyncAnthropic` that we use (tests pass a fake)."""

    @property
    def messages(self) -> _Messages: ...


def make_client(api_key: str) -> ModelClient:
    # max_retries=0: the single retry is ours (call_model), so retries do not multiply.
    return anthropic.AsyncAnthropic(api_key=api_key, max_retries=0)  # pyright: ignore[reportReturnType]


_RETRYABLE = (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError)


async def call_model(client: ModelClient, *, agent: str = "", **kwargs: Any) -> Message:
    """One messages.create call with one retry on a network/overload error. Logs only counters."""
    for attempt in (1, 2):
        started = time.monotonic()
        try:
            msg = await client.messages.create(**kwargs)
        except _RETRYABLE as exc:
            log.warning("model call failed type=%s attempt=%d", type(exc).__name__, attempt)
            if attempt == 2:
                raise AgentError("model_unavailable") from None
            continue
        except anthropic.APIError as exc:
            log.warning("model call rejected type=%s", type(exc).__name__)
            raise AgentError("model_error") from None
        u = msg.usage
        log.info(
            "model call agent=%s model=%s ms=%d in=%d out=%d cache_read=%s cache_write=%s stop=%s",
            agent,
            kwargs.get("model"),
            (time.monotonic() - started) * 1000,
            u.input_tokens,
            u.output_tokens,
            u.cache_read_input_tokens,
            u.cache_creation_input_tokens,
            msg.stop_reason,
        )
        searches = getattr(getattr(u, "server_tool_use", None), "web_search_requests", 0) or 0
        if searches:  # a counter only: the query text may carry chat content
            log.info("tool name=web_search count=%d", searches)
        return msg
    raise AssertionError("unreachable")  # pragma: no cover


class ClaudeRuntime:
    def __init__(self, client: ModelClient, model: str, web_search_max_uses: int = 0) -> None:
        self._client = client
        self._model = model
        self._web_max = web_search_max_uses  # 0 = the web search tool is not offered

    async def run(
        self,
        *,
        system: str,
        user: str,
        tools: Sequence[Tool],
        limits: Limits,
        on_step: StepHook | None = None,
        images: Sequence[Image] = (),
        agent: str = "",
    ) -> Draft | None:
        try:
            async with asyncio.timeout(limits.timeout_seconds):
                return await self._loop(system, user, tools, limits, on_step, images, agent)
        except TimeoutError:
            raise AgentError("timeout") from None

    async def _loop(
        self,
        system: str,
        user: str,
        tools: Sequence[Tool],
        limits: Limits,
        on_step: StepHook | None,
        images: Sequence[Image],
        agent: str,
    ) -> Draft | None:
        by_name = {t.name: t for t in tools}
        api_tools: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in tools
        ]
        api_tools.append(FINISH_SPEC)
        if self._web_max > 0:
            api_tools.append(
                {"type": WEB_SEARCH_TYPE, "name": "web_search", "max_uses": self._web_max}
            )
            system += WEB_SEARCH_RULE
        # Static prefix (tools + system) is cached; the variable part is only in `messages`.
        system_blocks = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        first: str | list[dict[str, Any]] = user
        if images:  # images go before the text, as the API docs advise
            first = [
                *(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": im.media_type,
                            "data": base64.b64encode(im.data).decode(),
                        },
                    }
                    for im in images
                ),
                {"type": "text", "text": user},
            ]
        messages: list[dict[str, Any]] = [{"role": "user", "content": first}]
        actions: list[Action] = []
        deadline = asyncio.get_running_loop().time() + limits.timeout_seconds

        for i in range(limits.max_iterations):
            last = i == limits.max_iterations - 1
            msg = await call_model(
                self._client,
                agent=agent,
                model=self._model,
                max_tokens=AGENT_MAX_TOKENS,
                system=system_blocks,
                tools=api_tools,
                messages=messages,
            )
            if msg.stop_reason == "refusal":
                raise AgentError("refusal")
            if msg.stop_reason == "max_tokens":
                raise AgentError("truncated")
            uses = [b for b in msg.content if b.type == "tool_use"]
            if msg.stop_reason == "pause_turn":  # a long server-side search: send it back as is
                messages.append({"role": "assistant", "content": msg.content})
                continue
            if not uses:
                raise AgentError("no_finish")
            # Whole content goes back (thinking blocks must not be dropped between tool turns).
            messages.append({"role": "assistant", "content": msg.content})

            results: list[dict[str, Any]] = []
            rejected = False
            finish_ids: list[tuple[str, dict[str, Any]]] = []
            for use in uses:
                args: dict[str, Any] = use.input
                if use.name == FINISH_TOOL:
                    finish_ids.append((use.id, args))
                    continue
                tool = by_name.get(use.name)
                if tool is None:
                    results.append(_result(use.id, "unknown tool", error=True))
                    continue
                if on_step and tool.step:
                    await on_step(tool.step)
                started = time.monotonic()
                try:
                    out = await tool.run(args)
                except Exception as exc:  # a broken tool must not kill the loop silently
                    log.warning("tool failed name=%s type=%s", tool.name, type(exc).__name__)
                    out = ToolOutput("tool failed, try another way")
                log.info("tool name=%s ms=%d", tool.name, (time.monotonic() - started) * 1000)
                if out.action is not None:
                    actions.append(out.action)
                elif tool.kind == "propose":
                    rejected = True
                results.append(
                    _result(use.id, out.text, error=tool.kind == "propose" and out.action is None)
                )

            for fid, args in finish_ids:
                gist, proposal = args.get("gist"), args.get("proposal")
                if rejected:
                    results.append(
                        _result(fid, "not accepted: fix the rejected proposal first", True)
                    )
                elif not isinstance(gist, str) or not isinstance(proposal, str):
                    results.append(_result(fid, "gist and proposal must be strings", True))
                elif not actions:
                    return None
                elif (
                    not last
                    and deadline - asyncio.get_running_loop().time() >= GIST_RETRY_MIN_SECONDS
                    and (len(gist) > GIST_BUDGET or len(proposal) > PROPOSAL_BUDGET)
                ):
                    # Back to the model: display.py would cut the tail (and the deadline).
                    results.append(
                        _result(
                            fid,
                            f"too long: gist limit {GIST_BUDGET}, proposal limit {PROPOSAL_BUDGET} "
                            "characters. Shorten the words and keep what, when and the deadline.",
                            True,
                        )
                    )
                else:
                    tr, rtr = args.get("translation"), args.get("reply_translation")
                    return Draft(
                        gist=gist,
                        proposal=proposal,
                        actions=actions,
                        translation=tr if isinstance(tr, str) else "",
                        reply_translation=rtr if isinstance(rtr, str) else "",
                    )
            messages.append({"role": "user", "content": results})
        raise AgentError("iteration_limit")


def _result(tool_use_id: str, text: str, error: bool = False) -> dict[str, Any]:
    r: dict[str, Any] = {"type": "tool_result", "tool_use_id": tool_use_id, "content": text}
    if error:
        r["is_error"] = True
    return r
