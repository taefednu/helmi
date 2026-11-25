"""Undo window (spec section 9): approve holds the card N s on the server before the executor."""

import asyncio
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from nod.adapters.fake import FakeTelegram
from nod.app import create_app
from nod.gateway import Hub
from nod.schemas import Card
from nod.settings import Settings

T0 = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
WINDOW = 5


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


def _card(cid: str = "01JUNDO") -> Card:
    return Card.model_validate(
        {
            "id": cid, "version": 1, "status": "pending", "created_at": T0, "source": "incoming",
            "from": "Amal", "gist": "g", "proposal": "Reply", "preview": "hi",
            "actions": [
                {"kind": "tg.send_message", "chat_id": "c1", "chat_title": "Amal", "text": "hi"}
            ],
        }
    )  # fmt: skip


class Env:
    def __init__(self, client: TestClient, hub: Hub, clock: Clock) -> None:
        self.client, self.hub, self.clock = client, hub, clock

    def call(self, fn: Callable[[], Any]) -> Any:
        return self.client.portal.call(fn)  # pyright: ignore[reportOptionalMemberAccess]

    def sends(self) -> int:
        tg = cast(FakeTelegram, self.hub.ports.telegram)
        return [c[0] for c in tg.calls].count("send_message")

    def decide(self, decision: str, version: int = 1, cid: str = "01JUNDO") -> str:
        return self.call(lambda: self.hub.decide(cid, decision, version)).outcome  # type: ignore[arg-type]

    def tick(self, seconds: float) -> None:
        """Move the clock, let the due cards start and wait for their executions."""
        self.clock.t += timedelta(seconds=seconds)

        async def go() -> None:
            await self.hub.run_due()
            await asyncio.gather(*list(self.hub._tasks))  # pyright: ignore[reportPrivateUsage]

        self.call(go)

    def status(self, cid: str = "01JUNDO") -> str:
        card = self.call(lambda: self.hub.queue.get(cid))
        return card.status


def _settings(monkeypatch: pytest.MonkeyPatch, db: str = ":memory:") -> Settings:
    monkeypatch.setenv("NOD_MODE", "mock")
    monkeypatch.setenv("NOD_DB_PATH", db)
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    monkeypatch.setenv("NOD_UNDO_SECONDS", str(WINDOW))
    return Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Generator[Env]:
    clock = Clock()
    app = create_app(_settings(monkeypatch), clock)
    with TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000)) as c:
        e = Env(c, app.state.hub, clock)
        e.call(lambda: e.hub.queue.create(_card(), clock()))
        yield e


def test_no_undo_sends_exactly_once_after_the_window(env: Env) -> None:
    assert env.decide("approve") == "applied"
    env.tick(WINDOW - 1)
    assert env.sends() == 0 and env.status() == "approved"
    env.tick(2)
    env.tick(1)  # a second pass finds nothing to start
    assert env.sends() == 1 and env.status() == "done"


# tz: INV-4
def test_undo_in_the_window_sends_nothing(env: Env) -> None:
    env.decide("approve")
    env.tick(2)
    assert env.decide("undo") == "applied"
    card = env.call(lambda: env.hub.queue.get("01JUNDO"))
    assert (card.status, card.version) == ("pending", 2)
    env.tick(60)
    assert env.sends() == 0 and env.status() == "pending"


# tz: INV-3
def test_double_approve_and_approve_after_undo_send_once(env: Env) -> None:
    assert env.decide("approve") == "applied"
    assert env.decide("approve") == "already"
    assert env.decide("undo") == "applied"
    assert env.decide("approve", version=1) == "stale"  # the old tap cannot re-approve
    assert env.decide("undo", version=1) == "stale"
    env.tick(60)
    assert env.sends() == 0
    assert env.decide("approve", version=2) == "applied"  # the user looked again and tapped
    env.tick(WINDOW + 1)
    assert env.sends() == 1


def test_stale_version_is_rejected(env: Env) -> None:
    assert env.decide("approve", version=9) == "stale"
    assert env.status() == "pending"
    env.tick(60)
    assert env.sends() == 0


def test_undo_after_the_window_is_too_late(env: Env) -> None:
    env.decide("approve")
    env.clock.t += timedelta(seconds=WINDOW + 1)  # window over, the timer has not run yet
    assert env.decide("undo") == "already"
    env.tick(0)
    assert env.sends() == 1
    assert env.decide("undo") == "already"


def test_rest_undo(env: Env) -> None:
    c = env.client
    assert c.post("/api/cards/01JUNDO/approve", json={"version": 1}).status_code == 202
    r = c.post("/api/cards/01JUNDO/undo", json={"version": 1})
    assert r.status_code == 200 and (r.json()["status"], r.json()["version"]) == ("pending", 2)
    assert c.post("/api/cards/01JUNDO/undo", json={"version": 1}).status_code == 409  # stale
    c.post("/api/cards/01JUNDO/approve", json={"version": 2})
    env.clock.t += timedelta(seconds=WINDOW + 1)
    late = c.post("/api/cards/01JUNDO/undo", json={"version": 2})
    assert late.status_code == 409 and late.json()["status"] == "approved"
    assert c.post("/api/cards/zzz/undo", json={"version": 1}).status_code == 404


def test_approved_card_reports_time_left(env: Env) -> None:
    env.decide("approve")
    env.clock.t += timedelta(seconds=2)
    card = env.call(lambda: env.hub.queue.get("01JUNDO"))
    assert card.undo_ms == (WINDOW - 2) * 1000
    assert env.client.get("/api/queue").json()[0]["undo_ms"] == (WINDOW - 2) * 1000


def test_restart_inside_the_window_returns_to_pending_and_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, clock = _settings(monkeypatch, str(tmp_path / "n.sqlite")), Clock()
    app1 = create_app(settings, clock)
    with TestClient(app1) as c1:
        e = Env(c1, app1.state.hub, clock)
        e.call(lambda: e.hub.queue.create(_card(), clock()))
        assert e.decide("approve") == "applied"
    app2 = create_app(settings, clock)  # the process died inside the window
    with TestClient(app2) as c2:
        e2 = Env(c2, app2.state.hub, clock)
        assert (e2.status(), e2.sends()) == ("pending", 0)
        e2.tick(WINDOW + 60)
        assert e2.sends() == 0
