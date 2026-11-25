"""INV-5: raw texts of correspondents, voice transcripts and audio never reach logs or SQLite.
Agent output (gist, proposal, reply draft) may be stored; the fake agent never echoes the canary."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests import test_series
from tests.test_live import FakeStt, msg
from tests.test_series import Series

make_series = test_series.make_series  # the fixture, shared

CANARY = "CANARY-7f3a"


class Wall:
    def __init__(self) -> None:
        self.t = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t


def _leaks(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> list[str]:
    found = [f"log: {r.name}" for r in caplog.records if CANARY in r.getMessage()]
    for f in tmp_path.rglob("*"):  # nod.db, nod.db-wal, nod.db-journal, a stray file
        if f.is_file() and CANARY.encode() in f.read_bytes():
            found.append(f"file: {f.name}")
    return found


def test_canary_in_text_voice_and_photo_is_nowhere_in_logs_or_db(
    make_series: Callable[..., Series],
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    for name in ("", "nod", "uvicorn"):
        logging.getLogger(name).setLevel(logging.DEBUG)
    caplog.set_level(logging.DEBUG)
    wall = Wall()
    env = make_series(FakeStt(f"voice {CANARY}"), now=wall, db_path=str(tmp_path / "nod.db"),
                      undo_seconds=5)  # fmt: skip
    hub: Any = env.ingest.hub
    quiet = hub.settings.series_silence_seconds

    def series(first_id: int) -> None:
        env.deliver(msg(msg_id=first_id, text=f"text {CANARY}"))
        env.deliver(msg(msg_id=first_id + 1, text="", voice_seconds=4))
        env.deliver(msg(msg_id=first_id + 2, text=f"caption {CANARY}", photo=True))
        env.clock.t += quiet
        env.close()

    def call(fn: Callable[[], Any]) -> Any:
        return env.client.portal.call(fn)  # pyright: ignore[reportOptionalMemberAccess]

    series(10)
    series(20)
    first, second = sorted(env.queue(), key=lambda c: c["id"])
    for c in (first, second):  # the client gets the raw text (memory only), nothing else has it
        assert CANARY in c["incoming"]
        assert CANARY not in str({k: v for k, v in c.items() if k != "incoming"})
    assert call(lambda: hub.decide(first["id"], "approve", 1)).outcome == "applied"
    assert call(lambda: hub.decide(first["id"], "undo", 1)).outcome == "applied"  # undone
    assert call(lambda: hub.decide(second["id"], "approve", 1)).outcome == "applied"
    wall.t += timedelta(seconds=6)

    async def run() -> None:
        await hub.run_due()
        await asyncio.gather(*list(hub._tasks))

    call(run)
    assert len(env.tg.sent) == 1  # the undone card sent nothing, the other went out
    assert _leaks(tmp_path, caplog) == []
