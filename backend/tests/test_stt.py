import io
import logging
import wave

import httpx
import pytest

from nod.settings import Settings
from nod.stt import (
    GroqStt,
    NoSpeech,
    OpenAIStt,
    SttError,
    _build,  # pyright: ignore[reportPrivateUsage]
    make_all_stt,
    make_stt,
    pcm_to_wav,
)

SECRET_TEXT = "sekret transcript words"


def _settings(mp: pytest.MonkeyPatch, **vals: str) -> Settings:
    for k in ("STT_PROVIDER", "GROQ_API_KEY", "OPENAI_API_KEY"):
        mp.delenv(k, raising=False)
    for k, v in vals.items():
        mp.setenv(k, v)
    return Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


def _stt(
    mp: pytest.MonkeyPatch, provider: str, transport: httpx.MockTransport
) -> GroqStt | OpenAIStt:
    s = _settings(mp, GROQ_API_KEY="gk", OPENAI_API_KEY="ok")
    stt = _build(s, provider, transport)
    assert isinstance(stt, GroqStt | OpenAIStt)
    return stt


@pytest.mark.parametrize(
    ("provider", "url", "model"),
    [
        ("groq", "https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3-turbo"),
        ("openai", "https://api.openai.com/v1/audio/transcriptions", "gpt-4o-transcribe"),
    ],
)
async def test_request_shape(
    monkeypatch: pytest.MonkeyPatch, provider: str, url: str, model: str
) -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"text": f" {SECRET_TEXT} "})

    stt = _stt(monkeypatch, provider, httpx.MockTransport(handler))
    assert await stt.transcribe(b"AUDIO", "v.ogg") == SECRET_TEXT
    req = seen[0]
    assert str(req.url) == url
    assert req.headers["authorization"] == f"Bearer {'gk' if provider == 'groq' else 'ok'}"
    body = req.content
    assert b'name="file"; filename="v.ogg"' in body
    assert b"AUDIO" in body
    assert f'name="model"\r\n\r\n{model}'.encode() in body
    assert b'name="language"\r\n\r\nru' in body
    assert b'name="response_format"\r\n\r\njson' in body


@pytest.mark.parametrize("status", [401, 500])
async def test_http_error_hides_body(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(status, text=SECRET_TEXT))
    with pytest.raises(SttError) as e:
        await _stt(monkeypatch, "groq", t).transcribe(b"x", "a.wav")
    assert str(status) in str(e.value)
    assert SECRET_TEXT not in str(e.value)


async def test_timeout_and_empty_and_bad_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(SttError, match="ReadTimeout"):
        await _stt(monkeypatch, "openai", httpx.MockTransport(boom)).transcribe(b"x", "a.wav")
    empty = httpx.MockTransport(lambda r: httpx.Response(200, json={"text": "  "}))
    with pytest.raises(NoSpeech, match="no speech"):
        await _stt(monkeypatch, "openai", empty).transcribe(b"x", "a.wav")
    bad = httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
    with pytest.raises(SttError, match="bad response"):
        await _stt(monkeypatch, "openai", bad).transcribe(b"x", "a.wav")


async def test_logs_have_no_transcript(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"text": SECRET_TEXT}))
    with caplog.at_level(logging.DEBUG):
        await _stt(monkeypatch, "groq", t).transcribe(b"12345", "a.wav")
    assert "5 bytes" in caplog.text
    assert SECRET_TEXT not in caplog.text


def test_make_stt_by_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    assert make_stt(_settings(monkeypatch)) is None
    assert make_stt(_settings(monkeypatch, STT_PROVIDER="groq")) is None  # no key
    groq = _settings(monkeypatch, STT_PROVIDER="groq", GROQ_API_KEY="k")
    assert isinstance(make_stt(groq), GroqStt)
    oai = _settings(monkeypatch, STT_PROVIDER="openai", OPENAI_API_KEY="k")
    assert isinstance(make_stt(oai), OpenAIStt)
    assert make_stt(_settings(monkeypatch, GROQ_API_KEY="k")) is None  # provider not chosen


def test_make_all_stt(monkeypatch: pytest.MonkeyPatch) -> None:
    assert make_all_stt(_settings(monkeypatch)) == {}
    both = make_all_stt(_settings(monkeypatch, GROQ_API_KEY="a", OPENAI_API_KEY="b"))
    assert list(both) == ["groq", "openai"]


def test_pcm_to_wav() -> None:
    pcm = b"\x01\x00" * 160
    with wave.open(io.BytesIO(pcm_to_wav(pcm))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert w.getnframes() == 160


# tz: NF-1
async def test_one_retry_on_network_error_or_5xx(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def flaky(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("down", request=req)
        return httpx.Response(200, json={"text": "ok"})

    assert await _stt(monkeypatch, "groq", httpx.MockTransport(flaky)).transcribe(b"x", "a") == "ok"
    assert len(calls) == 2
    calls.clear()

    def always_5xx(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503)

    with pytest.raises(SttError, match="503"):
        await _stt(monkeypatch, "groq", httpx.MockTransport(always_5xx)).transcribe(b"x", "a")
    assert len(calls) == 2  # exactly one retry, then the failure is surfaced


@pytest.mark.parametrize("text", ["そのようにしました。", "...", "你好"])
async def test_no_speech_transcripts_are_dropped(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"text": text}))
    with pytest.raises(NoSpeech):
        await _stt(monkeypatch, "openai", t).transcribe(b"x", "a.wav")


async def test_russian_phrase_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"text": "Напиши Алине, ok"}))
    assert await _stt(monkeypatch, "openai", t).transcribe(b"x", "a.wav") == "Напиши Алине, ok"
