import time
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from nod.app import create_app
from nod.gateway import Hub
from nod.replay import ScenarioError, load_scenario
from nod.settings import Settings

DEMO = Path(__file__).resolve().parents[2] / "tools" / "replay" / "demo.jsonl"

CP1 = DEMO.with_name("cp-1.jsonl")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(DEMO))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    with TestClient(create_app(Settings(_env_file=None))) as c:  # pyright: ignore[reportCallIssue]
        yield c


def types_until(ws: Any, last: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while not out or out[-1]["type"] != last:
        m = ws.receive_json()
        if m["type"] not in ("status", "agents"):
            out.append(m)
    return out


def test_demo_is_valid() -> None:
    sc = load_scenario(DEMO)
    assert [r.t for r in sc.records].count("incoming") == 2
    assert sc.meta.now.utcoffset() == timedelta(hours=5)


def test_cp1_series_counter_follows_writing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(CP1))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    with TestClient(create_app(Settings(_env_file=None))) as c:  # pyright: ignore[reportCallIssue]
        with c.websocket_connect("/ws") as ws:
            ws.receive_json()
            c.post("/api/dev/inject", json={"chat": "100200300", "text": "pitch deck"})
            sts: list[dict[str, Any]] = []
            while True:
                m = ws.receive_json()
                if m["type"] == "status":
                    sts.append(m["payload"])
                if m["type"] == "card.new":
                    break
        assert (sts[0]["incoming"], sts[0]["incoming_from"]) == (1, "Amal")
        assert c.get("/api/status").json()["incoming"] == 0
        assert c.get("/api/queue").json()[0]["from"] == "Amal"


def test_bad_line_reports_line_number(tmp_path: Path) -> None:
    f = tmp_path / "bad.jsonl"
    f.write_text(
        '{"t":"meta","now":"2026-11-25T10:00:00+05:00"}\n'
        '{"t":"command","cards":[{"from":"A","gist":"g","proposal":"p","preview":"'
        + "x" * 4097
        + '","actions":[]}]}\n'
    )
    with pytest.raises(ScenarioError, match=r"bad\.jsonl:2:"):
        load_scenario(f)
    f.write_text('{"t":"meta","now":"2026-11-25T10:00:00"}\n')  # no offset
    with pytest.raises(ScenarioError, match=r":1:"):
        load_scenario(f)


def test_inject_thinking_steps_new(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        r = client.post(
            "/api/dev/inject", json={"chat": "100200300", "text": "встретимся в четверг в 3?"}
        )
        assert r.status_code == 202
        msgs = types_until(ws, "card.new")
        assert [m["type"] for m in msgs] == ["card.thinking"] + ["agent.step"] * 3 + ["card.new"]
        card = msgs[-1]["payload"]
        assert msgs[0]["payload"]["card_id"] == card["id"] and card["status"] == "pending"
        # no matching record left for the same message: nothing happens
        client.post("/api/dev/inject", json={"chat": "100200300", "text": "четверг"})
        assert len(client.get("/api/queue").json()) == 1


def test_voice_command_two_cards_then_approve(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start", "payload": {"purpose": "command", "sample_rate": 16000}}
        )
        ws.send_bytes(b"\0" * 320)
        ws.send_json({"type": "audio.end", "payload": {}})
        msgs = types_until(ws, "card.new")
        msgs += types_until(ws, "card.new")
        assert [m["type"] for m in msgs].count("card.new") == 2
        cards = [m["payload"] for m in msgs if m["type"] == "card.new"]
        ws.send_json(
            {
                "type": "card.decide",
                "payload": {
                    "card_id": cards[0]["id"],
                    "decision": "approve",
                    "version": cards[0]["version"],
                },
            }
        )
        done = types_until(ws, "card.done")
        assert done[-1]["payload"]["card_id"] == cards[0]["id"]


def test_voice_edit_replaces_content(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        client.post("/api/dev/inject", json={"chat": "100200300", "text": "четверг"})
        card = types_until(ws, "card.new")[-1]["payload"]
        ws.send_json(
            {
                "type": "audio.start",
                "payload": {"purpose": "edit", "card_id": card["id"], "sample_rate": 16000},
            }
        )
        ws.send_json({"type": "audio.end", "payload": {}})
        upd = types_until(ws, "card.update")  # thinking
        upd += types_until(ws, "card.update")  # new content
        last = upd[-1]["payload"]
        assert last["status"] == "pending" and last["preview"] != card["preview"]


def test_clock_starts_at_meta_now(client: TestClient) -> None:
    hub: Hub = cast(FastAPI, client.app).state.hub
    t0 = hub.now()
    assert t0.isoformat().startswith("2026-11-25T10:00:0")
    time.sleep(0.05)
    assert hub.now() - t0 >= timedelta(milliseconds=40)


def test_replay_never_touches_the_live_db_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = tmp_path / "live.sqlite"
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_DB_PATH", str(live))
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(DEMO))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    with TestClient(create_app(Settings(_env_file=None))):  # pyright: ignore[reportCallIssue]
        pass
    assert not live.exists()
