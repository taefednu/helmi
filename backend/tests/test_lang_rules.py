"""F33 language rules in model calls (i18n.md sections 1-2), STT acceptance, detect_lang."""

import httpx
import pytest

from nod.agent.claude import ClaudeRuntime
from nod.agent.inbox import InboxAgent
from nod.lang import LangCtx, detect_lang, lang_rules, reader_langs_default
from nod.settings import Settings
from nod.stt import GroqStt, NoSpeech
from tests.test_agent_support import NOW, FakeClient, FakeReader, reply, series, use

MSG = {"ru": "Встретимся завтра в пять, ты придёшь?", "en": "Shall we meet tomorrow at five?"}


def _agent(client: FakeClient) -> InboxAgent:
    s = Settings(NOD_AGENT_MAX_ITERATIONS=6)  # type: ignore[call-arg]
    return InboxAgent(ClaudeRuntime(client, "m"), FakeReader(), s, lambda: NOW)


def _client() -> FakeClient:
    # the model always returns translations: only the code decides whether they survive
    return FakeClient(
        reply(
            use("propose_reply", "p", text="ok"),
            use("finish", "f", gist="g", proposal="p", translation="T", reply_translation="RT"),
        )
    )


@pytest.mark.parametrize("ui", ["ru", "en"])
@pytest.mark.parametrize("msg", ["ru", "en"])
async def test_f33_1_both_read_no_translation(ui: str, msg: str) -> None:
    thread = detect_lang(MSG[msg])
    assert thread == msg
    ctx = LangCtx(ui, frozenset({"ru", "en"}), thread)
    assert not ctx.need_translation
    c = _client()
    d = await _agent(c).run(series(MSG[msg]), lang=ctx)
    assert d is not None and (d.translation, d.reply_translation) == ("", "")
    system = c.messages.calls[0]["system"][0]["text"]
    assert "need_translation: false" in system
    assert "reply_translation" not in system and "Translation is needed" not in system
    assert f"thread_lang: {'Russian (ru)' if msg == 'ru' else 'English (en)'}" in system


@pytest.mark.parametrize("ui", ["ru", "en"])
@pytest.mark.parametrize("msg", ["ru", "en"])
async def test_f33_2_only_ui_read_translate_when_language_differs(ui: str, msg: str) -> None:
    ctx = LangCtx(ui, frozenset({ui}), msg)
    assert ctx.need_translation == (ui != msg)
    c = _client()
    d = await _agent(c).run(series(MSG[msg]), lang=ctx)
    assert d is not None
    system = c.messages.calls[0]["system"][0]["text"]
    if ui == msg:
        assert (d.translation, d.reply_translation) == ("", "")
        assert "reply_translation" not in system
    else:
        assert (d.translation, d.reply_translation) == ("T", "RT")
        assert "reply_translation" in system and "need_translation: true" in system


async def test_f33_3_draft_in_thread_lang_translation_is_separate_and_not_sent() -> None:
    ctx = LangCtx("en", frozenset({"en"}), "ru")
    c = _client()
    d = await _agent(c).run(series(MSG["ru"]), lang=ctx)
    assert d is not None
    system = c.messages.calls[0]["system"][0]["text"]
    assert "propose_reply, propose_message) is always in thread_lang" in system
    assert "never translate them" in system  # quotes and names stay as written
    assert d.preview == "ok"  # what is sent is the model's reply text only
    assert d.reply_translation == "RT" and d.reply_translation not in d.preview


async def test_default_lang_keeps_old_behaviour() -> None:
    c = _client()
    d = await _agent(c).run(series("hi"))  # no lang: ui_lang only, thread unknown
    assert d is not None and d.translation == ""
    system = c.messages.calls[0]["system"][0]["text"]
    assert "need_translation: false" in system and "use the language of the chat" in system


def test_finish_schema_has_translation_fields() -> None:
    from nod.agent.claude import FINISH_SPEC

    props = FINISH_SPEC["input_schema"]["properties"]
    assert {"translation", "reply_translation"} <= set(props)


def test_lang_rules_unknown_thread_never_needs_translation() -> None:
    assert not LangCtx("ru", frozenset({"ru"}), None).need_translation
    assert "Translation is needed" not in lang_rules(LangCtx("ru", frozenset({"ru"})))


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Привет, как дела?", "ru"),
        ("Hello, how are you?", "en"),
        ("Привет, пришли мне файл please, спасибо", "ru"),  # mixed: the majority wins
        ("Please send me the file, спасибо", "en"),
        ("Salom, qalaysiz? Rahmat, yaxshi", "uz"),
        ("Men bugun ishlar bilan band, o'zim yozaman", "uz"),
        ("Men bugun o\u2019zim yozaman", "uz"),  # typographic apostrophe
        ("200", None),
        ("12:30", None),
        ("👍🙏", None),
        ("", None),
        ("xyz", None),
        ("そのようにしました", "ja"),
        ("你好", "zh"),
    ],
)
def test_detect_lang(text: str, want: str | None) -> None:
    assert detect_lang(text) == want


def test_reader_langs_default_adds_own_languages() -> None:
    assert reader_langs_default("en", ["Привет!", "ok see you tomorrow", "200"]) == {"en", "ru"}
    assert reader_langs_default("ru", []) == {"ru"}


def _stt(text: str) -> GroqStt:
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"text": text}))
    return GroqStt("http://x", "k", "m", "ru", 5.0, t)


async def test_stt_bare_number_from_a_correspondent_passes() -> None:
    assert await _stt("200").transcribe(b"x", "v.ogg", {"ru"}) == "200"
    assert await _stt("200").transcribe(b"x", "v.wav") == "200"  # glasses: digits count too


async def test_stt_foreign_script_dropped_unless_expected() -> None:
    with pytest.raises(NoSpeech):
        await _stt("そのようにしました").transcribe(b"x", "v.ogg", {"ru"})
    assert await _stt("Hello there").transcribe(b"x", "v.ogg", {"ru", "en"}) == "Hello there"
    with pytest.raises(NoSpeech):
        await _stt("Hello there").transcribe(b"x", "v.ogg", {"ru"})
    assert await _stt("そう").transcribe(b"x", "v.ogg", {"ru", "ja"}) == "そう"


@pytest.mark.parametrize("text", ["", "  ", "...", "🙂"])
async def test_stt_silence_is_no_speech(text: str) -> None:
    with pytest.raises(NoSpeech):
        await _stt(text).transcribe(b"x", "v.wav", {"ru", "en"})
