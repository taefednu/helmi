# ruff: noqa: RUF001  # Cyrillic phrases for the ru interface
"""F9-1 quality bar on the real model: 20 phrases (ru/en), 10 promises and 10 that are not.
Needs >= 8/10 promises found and <= 2/10 false positives. Run by hand: `pytest -m evals`
(costs money; not part of the normal run)."""

from datetime import datetime

import pytest

from nod.agent.claude import make_client
from nod.promises import Direction, detect_promise
from nod.settings import Settings

pytestmark = pytest.mark.evals

NOW = datetime.fromisoformat("2026-11-26T14:00:00+05:00")  # Thursday, Tashkent

# (direction, message): the user's own words are "mine", the other person's are "theirs".
PROMISES: list[tuple[Direction, str]] = [
    ("mine", "скину презу завтра"),
    ("mine", "I'll send you the deck tomorrow"),
    ("mine", "пришлю договор в понедельник до обеда"),
    ("mine", "I'll get you the invoice by Friday"),
    ("mine", "отправлю смету сегодня вечером"),
    ("theirs", "акты будут в пятницу"),
    ("theirs", "I'll send the signed contract on Monday"),
    ("theirs", "завтра пришлю фото с объекта"),
    ("theirs", "The report will be ready by Friday 5pm"),
    ("theirs", "скину реквизиты в субботу"),
]
NOT_PROMISES: list[tuple[Direction, str]] = [
    ("mine", "скинешь презу завтра?"),
    ("mine", "может быть пришлю как-нибудь"),
    ("mine", "I sent you the deck yesterday"),
    ("mine", "ok, thanks"),
    ("mine", "хотел бы я отдохнуть в пятницу"),
    ("theirs", "акты вчера отправил"),
    ("theirs", "Can you send me the invoice tomorrow?"),
    ("theirs", "посмотрим, возможно на следующей неделе"),
    ("theirs", "доброе утро!"),
    ("theirs", "Meeting is at 3pm tomorrow, see you there"),
]


async def _is_promise(direction: Direction, text: str) -> bool:
    s = Settings()  # type: ignore[call-arg]
    key = s.anthropic_api_key.get_secret_value()
    if not key:
        pytest.skip("ANTHROPIC_API_KEY is not set")
    f = await detect_promise(
        make_client(key), s.triage_model, direction, text, NOW, s.promise_timeout_seconds
    )
    return f.is_promise and f.confidence >= s.promise_min_confidence and f.day != "none"


# tz: F9-1
async def test_f9_1_accuracy_and_false_positives() -> None:
    found = [m for d, m in PROMISES if await _is_promise(d, m)]
    false = [m for d, m in NOT_PROMISES if await _is_promise(d, m)]
    assert len(found) >= 8, (
        f"found only {len(found)}/10; missed {set(m for _, m in PROMISES) - set(found)}"
    )
    assert len(false) <= 2, f"false positives: {false}"
