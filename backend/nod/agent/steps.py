# Cyrillic phrases for the ru interface
"""Texts of ``agent.step`` (NF-3): what the agent is doing, on the THINKING screen of the glasses.

Tools carry a key (``Tool.step``); the text follows NOD_LANG. A key that is not here is shown as
is. Never carries chat text (INV-5): it is a fixed phrase per tool.
"""

from collections.abc import Awaitable, Callable

from nod import display
from nod.agent.runtime import StepHook

STEP_MAX = 32  # AgentStep.text budget
STEPS: dict[str, dict[str, str]] = {
    "en": {
        "read_chat": "Reading the chat",
        "my_style": "Matching your style",
        "draft_reply": "Drafting a reply",
        "calendar": "Checking your calendar",
        "draft_message": "Drafting a message",
        "plan_event": "Planning the event",
    },
    "ru": {
        "read_chat": "Читаю чат",
        "my_style": "Подбираю твой стиль",
        "draft_reply": "Пишу ответ",
        "calendar": "Смотрю календарь",
        "draft_message": "Пишу сообщение",
        "plan_event": "Планирую событие",
    },
}


def step_text(lang: str, key: str) -> str:
    return display.fit(STEPS[lang].get(key, key), STEP_MAX)


def step_hook(emit: Callable[[str, str], Awaitable[None]], card_id: str, lang: str) -> StepHook:
    async def hook(key: str) -> None:
        await emit(card_id, step_text(lang, key))

    return hook
