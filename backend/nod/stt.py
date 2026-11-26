"""Speech-to-text: one interface, providers Groq and OpenAI (decision 25.11).

Audio is passed in memory and never stored (spec.md section 6). Logs carry sizes and
durations only, never the transcript.
"""

import array
import io
import logging
import math
import re
import time
import wave
from typing import Protocol

import httpx

from nod.settings import Settings

log = logging.getLogger(__name__)

GROQ_BASE = "https://api.groq.com/openai/v1"
OPENAI_BASE = "https://api.openai.com/v1"


class SttError(Exception):
    """Provider failed (network, auth, quota, timeout). Message must not contain audio text."""


class NoSpeech(SttError):
    """The audio held no speech (silence, or a transcript that is empty or in a foreign script)."""


def pcm_rms(pcm: bytes) -> float:
    """RMS of PCM s16le mono, in sample units."""
    a = array.array("h", pcm[: len(pcm) // 2 * 2])
    return math.sqrt(sum(x * x for x in a) / len(a)) if a else 0.0


_LETTERS = re.compile("[a-zA-Z\u0430-\u044f\u0451\u0410-\u042f\u0401]")


def is_speech(text: str, hint: str) -> bool:
    """False for an empty or letterless transcript and, on a ru/en hint, for one with no Latin or
    Cyrillic letter (STT on silence invents Japanese or Chinese). Other hints: any letter passes."""
    if not any(c.isalpha() for c in text):
        return False
    return hint.lower() not in ("ru", "en") or _LETTERS.search(text) is not None


class Stt(Protocol):
    async def transcribe(self, audio: bytes, filename: str) -> str:
        """Return the transcript. ``filename`` extension tells the format (.wav, .ogg, .oga)."""
        ...


def pcm_to_wav(pcm: bytes, sample_rate: int = 16000) -> bytes:
    """Glasses PCM (s16le mono) -> WAV bytes in memory."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


class _HttpStt:
    """OpenAI-compatible /audio/transcriptions. Errors carry status or type only."""

    name = ""

    def __init__(
        self,
        base: str,
        api_key: str,
        model: str,
        language: str,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base, self._key, self._model = base, api_key, model
        self._language, self._timeout, self._transport = language, timeout, transport

    async def transcribe(self, audio: bytes, filename: str) -> str:
        started = time.monotonic()
        data = {"model": self._model, "response_format": "json"}
        if self._language:
            data["language"] = self._language
        try:
            for attempt in (1, 2):  # NF-1: one retry on a network error or 5xx (idempotent)
                try:
                    async with httpx.AsyncClient(
                        timeout=self._timeout, transport=self._transport
                    ) as c:
                        r = await c.post(
                            f"{self._base}/audio/transcriptions",
                            headers={"Authorization": f"Bearer {self._key}"},
                            data=data,
                            files={"file": (filename, audio)},
                        )
                except httpx.HTTPError as e:
                    if attempt == 2:
                        raise SttError(f"{self.name}: {type(e).__name__}") from None
                    continue
                if r.status_code < 500 or attempt == 2:
                    break
        finally:
            log.info("stt %s: %d bytes, %.2fs", self.name, len(audio), time.monotonic() - started)
        if r.status_code != 200:
            raise SttError(f"{self.name}: HTTP {r.status_code}")
        try:
            text = str(r.json()["text"]).strip()
        except (ValueError, KeyError, TypeError):
            raise SttError(f"{self.name}: bad response") from None
        if not is_speech(text, self._language):
            raise NoSpeech(f"{self.name}: no speech in transcript")
        return text


class GroqStt(_HttpStt):
    name = "groq"


class OpenAIStt(_HttpStt):
    name = "openai"


def _build(
    settings: Settings, provider: str, transport: httpx.AsyncBaseTransport | None = None
) -> Stt | None:
    if provider == "groq":
        key, cls, base, model = settings.groq_api_key, GroqStt, GROQ_BASE, settings.stt_model_groq
    elif provider == "openai":
        key, cls = settings.openai_api_key, OpenAIStt
        base, model = OPENAI_BASE, settings.stt_model_openai
    else:
        return None
    if not key.get_secret_value():
        return None
    return cls(
        base,
        key.get_secret_value(),
        model,
        settings.stt_language_hint,
        settings.stt_timeout_seconds,
        transport,
    )


def make_stt(settings: Settings) -> Stt | None:
    """The live provider from STT_PROVIDER, or None when STT or its key is not set."""
    return _build(settings, settings.stt_provider)


def make_all_stt(settings: Settings) -> dict[str, Stt]:
    """Every provider that has a key (for the bench)."""
    found = {p: _build(settings, p) for p in ("groq", "openai")}
    return {p: s for p, s in found.items() if s is not None}
