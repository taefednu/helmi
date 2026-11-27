"""F33 on the card path, the case that matters for the demo: the other person writes Uzbek (Latin),
the user's interface is English and he reads only English. The scripted model does what the
language block of its prompt tells it (it is NOT told to translate by the test), so a prompt
that lost need_translation / thread_lang shows up as a missing translation or a wrong language."""

import time
from collections.abc import Callable, Sequence

from nod.agent.lang import detect_lang
from nod.agent.runtime import Draft, Image, Limits, StepHook, Tool
from nod.chat_policy import ChatInfo
from tests.test_live import msg
from tests.test_series import FakeRuntime, Series
from tests.test_series import make_series as make_series  # fixture re-export

UZ_IN = (
    "Juma kuni soat 15:00 da uchrashsak bo'ladimi? Men sizga havolani ertalab yuboraman, rahmat."
)
UZ_OUT = "Ha, juma kuni soat 15:00 da uchrashamiz. Rahmat!"
EN_IN = "Can we meet on Friday at 15:00? I will send you the link in the morning, thanks."
EN_OUT = "Yes, Friday at 15:00 works. Thanks!"


class Obedient(FakeRuntime):
    """Reads the language block like a model would: the reply in thread_lang, translations only
    when need_translation is true."""

    def __init__(self) -> None:
        super().__init__()
        self.systems: list[str] = []
        self.users_seen: list[str] = []

    async def run(
        self, *, system: str, user: str, tools: Sequence[Tool], limits: Limits,
        on_step: StepHook | None = None, images: Sequence[Image] = (), agent: str = "",
    ) -> Draft | None:  # fmt: skip
        self.systems.append(system)
        self.users_seen.append(user)
        thread = "uz" if "thread_lang: Uzbek (Latin script) (uz)" in system else "?"
        self.reply = UZ_OUT if thread == "uz" else "?"
        d = await super().run(
            system=system, user=user, tools=tools, limits=limits, on_step=on_step,
            images=images, agent=agent,
        )  # fmt: skip
        assert d is not None
        if "need_translation: true" not in system:
            return d
        return Draft(d.gist, d.proposal, d.actions, translation=EN_IN, reply_translation=EN_OUT)


def test_the_detector_knows_uzbek_latin() -> None:
    assert detect_lang(UZ_IN) == "uz" and detect_lang(EN_IN) == "en"


# tz: F33-3, INV-8
def test_uzbek_to_an_english_reader_card_translation_draft_in_uzbek_original_sent(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(ui_lang="en")
    hub = env.ingest.hub
    env.client.portal.call(hub.langs.set_chosen, ["en"])  # pyright: ignore[reportOptionalMemberAccess]
    env.rt = rt = Obedient()
    env.ingest.runtime = rt  # type: ignore[assignment]
    env.ingest._agent._runtime = rt  # type: ignore[union-attr]  # pyright: ignore
    env.deliver(msg(text=UZ_IN))
    env.clock.t += 25
    env.close()
    card = env.queue()[-1]

    system = rt.systems[-1]  # what the model was told, by the code
    for line in (
        "Interface language: English (en)",
        "reader_langs (the user reads these without translation): English (en)",
        "thread_lang: Uzbek (Latin script) (uz)",
        "need_translation: true",
    ):
        assert line in system
    assert "Juma kuni soat 15:00" in rt.users_seen[-1]  # the model sees the original text

    assert card["thread_lang"] == "uz"
    assert card["translation"] == EN_IN  # the incoming text in ui_lang
    assert card["preview"] == UZ_OUT  # the draft is in the language of the thread
    assert card["actions"][0]["text"] == UZ_OUT
    assert card["reply_translation"] == EN_OUT  # shown to the user, never sent

    r = env.client.post(f"/api/cards/{card['id']}/approve?token={env.token}", json={"version": 1})
    assert r.status_code == 202
    for _ in range(200):
        if env.tg.sent:
            break
        time.sleep(0.05)
    assert [t for _, t, _ in env.tg.sent] == [UZ_OUT]  # only the Uzbek original (INV-8)


# tz: glasses draft <= 3 lines (review 27.11): a longer reply flags the card, the text stays whole
def test_a_reply_over_three_glasses_lines_marks_the_card_long(
    make_series: Callable[..., Series],
) -> None:
    from nod.schemas import GLASSES_REPLY_MAX

    env = make_series(ui_lang="en")
    env.deliver(msg(text=EN_IN))
    env.clock.t += 25
    env.close()
    short = env.queue()[-1]
    assert "long" not in short  # the default reply is short: absent, not false

    env.rt.reply = "Price list: " + "item, " * 30  # the user's instruction may need more
    env.deliver(msg(chat=ChatInfo("private", 8, 8, ("rustam",)), chat_title="Rustam", text=EN_IN))
    env.clock.t += 25
    env.close()
    card = next(c for c in env.queue() if c["id"] != short["id"])
    assert len(card["preview"]) > GLASSES_REPLY_MAX
    assert card["long"] is True and card["preview"] == env.rt.reply  # never cut


def test_the_prompts_ask_for_three_short_lines() -> None:
    from nod.agent.errands import errands_system
    from nod.agent.inbox import INBOX_SYSTEM
    from nod.schemas import GLASSES_REPLY_MAX

    for prompt in (INBOX_SYSTEM, errands_system("en", "")):
        assert f"at most 3 short lines, up to {GLASSES_REPLY_MAX} characters" in prompt.replace(
            "\\\n", ""
        ).replace("  ", " ")
        assert "unless the user's instruction" in prompt
