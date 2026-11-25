"""Shared fakes for agent tests: scripted model client and chat reader (no network)."""

from datetime import UTC, datetime
from typing import Any

import anthropic
import httpx2
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

from nod.agent.inbox import ChatMessage, InboxInput, SeriesItem

NOW = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)  # Thu 14:00 Tashkent


def reply(*blocks: Any, stop: str = "tool_use") -> Message:
    return Message.model_construct(
        id="msg_1",
        type="message",
        role="assistant",
        model="fake",
        content=list(blocks),
        stop_reason=stop,
        stop_sequence=None,
        usage=Usage(input_tokens=10, output_tokens=5),
    )


def use(name: str, id_: str = "t1", **inp: Any) -> ToolUseBlock:
    return ToolUseBlock(type="tool_use", id=id_, name=name, input=inp)


def text(s: str) -> TextBlock:
    return TextBlock(type="text", text=s)


def conn_error() -> anthropic.APIConnectionError:
    return anthropic.APIConnectionError(request=httpx2.Request("POST", "http://x"))


class FakeMessages:
    def __init__(self, script: list[Message | Exception]) -> None:
        self.script = script
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Message:
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeClient:
    def __init__(self, *script: Message | Exception) -> None:
        self.messages = FakeMessages(list(script))


class FakeReader:
    def __init__(self, history: list[ChatMessage] | None = None, style: list[str] | None = None):
        self.history = history or []
        self.style = style or []
        self.asked: list[tuple[str, int]] = []

    async def recent_messages(self, chat_id: str, limit: int) -> list[ChatMessage]:
        self.asked.append((chat_id, limit))
        return self.history[-limit:]

    async def my_style(self, chat_id: str) -> list[str]:
        return self.style


def series(*texts: str, chat_id: str = "42") -> InboxInput:
    return InboxInput(
        chat_id=chat_id,
        chat_title="Amal",
        sender_name="Amal",
        items=[SeriesItem("text", t) for t in texts],
    )
