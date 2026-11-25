"""Speech-to-text: one interface, providers Groq and OpenAI (decision 25.11).

Audio is passed in memory and never stored (spec.md section 6). Logs carry sizes and
durations only, never the transcript.
"""

import io
import wave
from typing import Protocol

from nod.settings import Settings


class SttError(Exception):
    """Provider failed (network, auth, quota, timeout). Message must not contain audio text."""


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


def make_stt(settings: Settings) -> Stt | None:
    """The live provider from STT_PROVIDER, or None when STT is not configured."""
    return None  # providers land in phase 3 task B
