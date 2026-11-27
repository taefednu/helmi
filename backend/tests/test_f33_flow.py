"""F33 at flow level: the code decides who needs a translation, the draft is in the language of
the thread, the translation is shown and never sent. Time is a fake clock, nothing sleeps."""

import time
from collections.abc import Callable, Sequence
from typing import Any

import pytest

from nod.agent.runtime import Draft, Image, Limits, StepHook, Tool
from tests.test_live import msg
from tests.test_series import FakeRuntime, Series
from tests.test_series import make_series as make_series  # fixture re-export

RU = "Привет, созвонимся завтра в пять?"
EN = "Hello, can we call tomorrow at five?"
UZ = "Salom, ertaga qo'ng'iroq qilamizmi? Rahmat"


class TransRuntime(FakeRuntime):
    """A model that ALWAYS translates, even when it was not told to: the code must drop it."""

    def __init__(self) -> None:
        super().__init__()
        self.systems: list[str] = []

    async def run(
        self, *, system: str, user: str, tools: Sequence[Tool], limits: Limits,
        on_step: StepHook | None = None, images: Sequence[Image] = (), agent: str = "",
    ) -> Draft | None:  # fmt: skip
        self.systems.append(system)
        d = await super().run(
            system=system, user=user, tools=tools, limits=limits, on_step=on_step,
            images=images, agent=agent,
        )  # fmt: skip
        assert d is not None
        return Draft(d.gist, d.proposal, d.actions, translation="TR-IN", reply_translation="TR-OUT")


def _card(env: Series, text: str, **kw: Any) -> dict[str, Any]:
    env.rt = rt = TransRuntime()
    env.ingest.runtime = rt  # type: ignore[assignment]
    env.ingest._agent._runtime = rt  # type: ignore[union-attr]  # pyright: ignore
    env.deliver(msg(text=text, **kw))
    env.clock.t += 25
    env.close()
    return env.queue()[-1]


def _readers(env: Series, langs: list[str] | None) -> None:
    hub = env.ingest.hub
    env.client.portal.call(hub.langs.set_chosen, langs)  # pyright: ignore[reportOptionalMemberAccess]


# tz: F33-1
@pytest.mark.parametrize("ui", ["ru", "en"])
@pytest.mark.parametrize("text", [RU, EN])
def test_no_translation_when_both_languages_are_read(
    make_series: Callable[..., Series], ui: str, text: str
) -> None:
    env = make_series(ui_lang=ui)
    _readers(env, ["ru", "en"])
    card = _card(env, text)
    assert "translation" not in card and "reply_translation" not in card
    assert card["thread_lang"] == ("ru" if text == RU else "en")  # always, once known
    assert "need_translation: false" in env.rt.systems[-1]  # type: ignore[attr-defined]


# tz: F33-2
@pytest.mark.parametrize("ui", ["ru", "en"])
@pytest.mark.parametrize("text", [RU, EN])
def test_translation_only_when_the_thread_is_not_read(
    make_series: Callable[..., Series], ui: str, text: str
) -> None:
    env = make_series(ui_lang=ui)
    _readers(env, [ui])
    card = _card(env, text)
    foreign = (text == RU) != (ui == "ru")
    assert (card.get("translation") == "TR-IN") is foreign
    assert (card.get("reply_translation") == "TR-OUT") is foreign


# tz: F33-3, INV-8
def test_draft_in_thread_lang_and_only_the_original_is_sent(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(ui_lang="ru")
    _readers(env, ["ru"])
    card = _card(env, UZ)
    system = env.rt.systems[-1]  # type: ignore[attr-defined]
    assert "thread_lang: Uzbek (Latin script) (uz)" in system and "need_translation: true" in system
    assert card["reply_translation"] == "TR-OUT" and card["thread_lang"] == "uz"
    r = env.client.post(f"/api/cards/{card['id']}/approve?token={env.token}", json={"version": 1})
    assert r.status_code == 202
    for _ in range(200):
        if env.tg.sent:
            break
        time.sleep(0.05)
    assert [t for _, t, _ in env.tg.sent] == [env.rt.reply]  # the original, not TR-OUT


# tz: F33
def test_thread_lang_is_cached_when_a_message_says_nothing(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(ui_lang="ru")
    _card(env, UZ)
    card = _card(env, "👍👍")  # nothing to detect: the cached language of the chat stays
    assert card["thread_lang"] == "uz"


# tz: F33
def test_languages_the_user_writes_in_join_reader_langs(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(ui_lang="ru")
    hub = env.ingest.hub
    call = env.client.portal.call  # pyright: ignore[reportOptionalMemberAccess]
    assert call(hub.langs.reader_langs, hub.now()) == {"ru"}
    for h in env.tg.out_handlers:
        call(h, msg(text="Thanks, see you tomorrow at the office"))
    assert call(hub.langs.reader_langs, hub.now()) == {"ru", "en"}
    _readers(env, ["ru"])  # a choice made by hand is not changed by learning
    for h in env.tg.out_handlers:
        call(h, msg(text="Rahmat, ertaga ko'rishamiz"))
    assert call(hub.langs.reader_langs, hub.now()) == {"ru"}


# tz: F33
def test_stt_gets_reader_langs_and_ui_lang(make_series: Callable[..., Series]) -> None:
    from tests.test_live import LOUD, FakeStt

    stt = FakeStt("привет")
    env = make_series(stt=stt, ui_lang="ru")
    _readers(env, ["en"])
    env.client.portal.call(env.ingest.voice, "command", None, LOUD * 40)  # pyright: ignore
    assert stt.langs == [frozenset({"ru", "en"})]


# tz: F33-7
def test_agent_made_in_russian_speaks_the_ui_language_and_answers_in_the_thread_language(
    make_series: Callable[..., Series],
) -> None:
    from datetime import UTC, datetime

    from nod.agent.spec import AgentSpec
    from nod.agent.triage import TriageResult
    from tests.test_agents_cp4 import spec_json

    env = make_series(ui_lang="en")
    _readers(env, ["en"])
    hub = env.ingest.hub
    spec = AgentSpec.model_validate(spec_json("Клиенты"))  # the instruction is in Russian
    created = env.client.portal.call(  # pyright: ignore[reportOptionalMemberAccess]
        hub.book.create, spec, "phone", datetime(2026, 11, 27, tzinfo=UTC)
    )

    async def to_agent(_: Any) -> TriageResult:
        return TriageResult(needs_action=True, reason="r", kind="question", agent=created.id)

    env.ingest.triage_fn = to_agent
    card = _card(env, RU)
    system = env.rt.systems[-1]  # type: ignore[attr-defined]
    assert card["agent_id"] == created.id and "Отвечай клиентам" in system
    assert "Interface language: English (en)" in system and "thread_lang: Russian (ru)" in system
    assert "need_translation: true" in system and card["translation"] == "TR-IN"
