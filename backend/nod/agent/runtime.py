"""Thin agent-engine interface: agent = prompt + tools on top of a runtime.

Nothing here knows the model SDK, so the engine can be swapped. Tools are only read or
propose (CLAUDE.md invariant): there is no write kind, and `Tool` refuses anything else.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from annotated_types import MaxLen

from nod.schemas import Action, Card, TgSendMessage

ToolKind = Literal["read", "propose"]
FINISH_TOOL = "finish"  # control tool, built into every runtime


def _budget(field_name: str) -> int:
    """Length budget of a Card field, taken from the contract so it is not duplicated."""
    for meta in Card.model_fields[field_name].metadata:
        if isinstance(meta, MaxLen):
            return meta.max_length
    raise LookupError(field_name)


GIST_BUDGET = _budget("gist")
PROPOSAL_BUDGET = _budget("proposal")


class AgentError(Exception):
    """The agent run failed (card becomes `failed`). `code` is short and free of any chat text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ToolOutput:
    text: str  # goes back to the model
    action: Action | None = None  # propose tools only: the action added to the draft


@dataclass(frozen=True)
class Tool:
    name: str
    kind: ToolKind
    description: str
    input_schema: dict[str, Any]
    run: Callable[[dict[str, Any]], Awaitable[ToolOutput]]
    step: str = ""  # human text for `agent.step` (not sent to the model)

    def __post_init__(self) -> None:
        if self.kind not in ("read", "propose") or self.name == FINISH_TOOL:
            raise ValueError(f"tool {self.name!r}: only read/propose kinds are allowed")


@dataclass(frozen=True)
class Image:
    """One image for the model, in memory only (never stored or logged)."""

    media_type: Literal["image/jpeg", "image/png", "image/gif", "image/webp"]
    data: bytes


@dataclass(frozen=True)
class Limits:
    max_iterations: int
    timeout_seconds: float


@dataclass(frozen=True)
class Draft:
    gist: str  # not yet cut to the display budgets: the caller trims before building a Card
    proposal: str
    actions: list[Action] = field(default_factory=lambda: list[Action]())
    call_user: str = ""  # a custom agent hands the case to the user: a note, never an action
    translation: str = ""  # F33: incoming text in ui_lang; only when need_translation
    reply_translation: str = ""  # F33: the draft in ui_lang, shown to the user, never sent

    @property
    def preview(self) -> str:
        """Exact text of the first message, shown on the card (spec section 9 item 7)."""
        for a in self.actions:
            if isinstance(a, TgSendMessage):
                return a.text
        return ""


StepHook = Callable[[str], Awaitable[None]]


class AgentRuntime(Protocol):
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
        """Run the loop. None = the agent decided to propose nothing; failure = AgentError."""
        ...
