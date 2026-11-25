"""Seam between the gateway and card sources (replay, agent).

An implementation puts cards into the queue itself and publishes them through the Hub
(``card_thinking``, ``agent_step``, ``card_new``, ``card_update``, ...). The gateway only delegates.
"""

from typing import Literal, Protocol

Purpose = Literal["command", "edit"]


class Ingest(Protocol):
    async def inject(self, chat: str, text: str | None, voice_fixture: str | None) -> None:
        """Simulate an incoming message (dev/replay)."""
        ...

    async def command(self, text: str) -> None:
        """A text command from the user."""
        ...

    async def voice(self, purpose: Purpose, card_id: str | None, pcm: bytes) -> None:
        """Audio between audio.start and audio.end (PCM s16le mono 16 kHz)."""
        ...

    async def cancel_voice(self, purpose: Purpose, card_id: str | None) -> None:
        """audio.cancel, overflow or disconnect. For edit the gateway already did cancel_edit."""
        ...
