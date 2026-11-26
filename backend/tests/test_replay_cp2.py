"""R1: demo path steps 1-3 (spec-v2 §4) through the Hub with the scripted cp-2 scenario."""

from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from nod.app import create_app
from nod.executor import Ports
from nod.replay import load_scenario
from nod.settings import Settings

REPLAY_DIR = Path(__file__).resolve().parents[2] / "tools" / "replay"


@pytest.mark.parametrize("path", sorted(REPLAY_DIR.glob("*.jsonl")), ids=lambda p: p.name)
def test_every_replay_script_is_valid(path: Path) -> None:
    assert load_scenario(path).records


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_LANG", "en")
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(REPLAY_DIR / "cp-2.en.jsonl"))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")  # no delays, undo window 0
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    with TestClient(create_app(Settings(_env_file=None))) as c:  # pyright: ignore[reportCallIssue]
        yield c


def until(ws: Any, last: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while not out or out[-1]["type"] != last:
        m = ws.receive_json()
        if m["type"] not in ("status", "agents"):
            out.append(m)
    return out


def approve(ws: Any, card: dict[str, Any]) -> None:
    ws.send_json(
        {
            "type": "card.decide",
            "payload": {"card_id": card["id"], "decision": "approve", "version": card["version"]},
        }
    )


def amal_card(client: TestClient, ws: Any) -> dict[str, Any]:
    client.post("/api/dev/inject", json={"chat": "100200300", "text": "thursday at 3?"})
    msgs = until(ws, "card.new")
    assert [m["type"] for m in msgs][:2] == ["card.thinking", "agent.step"]
    return cast(dict[str, Any], msgs[-1]["payload"])


def test_r1_demo_step_1(client: TestClient) -> None:
    """Glasses closed: the card exists with the series text and the bot message is queued."""
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()["payload"]
        assert [(a["id"], a["needs_you"]) for a in hello["agents"]] == [
            ("inbox", 0),
            ("errands", 1),
        ]
        assert [(i["id"], i["state"]) for i in hello["items"]] == [("item-alina", "needs_you")]
        card = amal_card(client, ws)
        assert card["from"] == "Amal" and card["incoming"].startswith("Amal:")
        client.get("/api/status")  # the notifier task has run
        assert client.app.state.outbox.sent == ["Amal: meeting on Thu — reply ready"]  # type: ignore[attr-defined]


def test_r1_demo_step_2(client: TestClient) -> None:
    """Inbox card -> tap -> done with a receipt for the sent message."""
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        card = amal_card(client, ws)
        approve(ws, card)
        done = until(ws, "card.done")[-1]["payload"]
        assert done["card_id"] == card["id"] and done["summary"] == ["Sent to Amal"]
        r = client.get(f"/api/receipts/{done['receipt_id']}").json()
        assert (r["kind"], r["target"]) == ("tg.message", "Amal")
        assert "Thursday at 3" in r["text"]


def test_r1_demo_step_3(client: TestClient) -> None:
    """Errand card: message + calendar event go out together, the item ends done with a receipt."""
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()["payload"]
        item = hello["items"][0]
        card = next(c for c in hello["queue"] if c["id"] == item["card_id"])
        assert card["agent_id"] == "errands" and item["ask"].startswith("Suggest 16:30")
        assert [a["kind"] for a in card["actions"]] == ["tg.send_message", "cal.create_event"]
        approve(ws, card)
        msgs = until(ws, "item.upsert")
        done = next(m["payload"] for m in msgs if m["type"] == "card.done")
        end = msgs[-1]["payload"]
        assert (end["state"], end.get("card_id"), end.get("ask")) == ("done", None, None)
        assert end["receipt_id"] == done["receipt_id"] is not None
        ports: Ports = client.app.state.hub.ports  # type: ignore[attr-defined]
        assert [c[0] for c in ports.calendar.calls if c[0] == "create_event"] == ["create_event"]  # type: ignore[attr-defined]
        assert [m["type"] for m in msgs].index("card.done") < len(msgs) - 1
