"""CP4 T4: demo path step 5 (spec-v2 §4). Hold on the main screen creates the agent "Clients" (the
recorded draft, no model), the incoming message is already a card under it; hold inside it with
"no apologies" rewrites the same card (same id, INV-8) and logs one history entry."""

from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from nod.adapters.fake import FakeTelegram
from nod.app import create_app
from nod.executor import Ports
from nod.gateway import Hub
from nod.settings import Settings

REPLAY_DIR = Path(__file__).resolve().parents[2] / "tools" / "replay"
NAME = {"en": "Clients", "ru": "Клиенты"}
CARD = "card-clients-landing"


def until(ws: WebSocketTestSession, *types: str) -> dict[str, Any]:
    for _ in range(100):
        m = ws.receive_json()
        assert m["type"] != "error", m["payload"]  # else the wait below would hang
        if m["type"] in types:
            return m["payload"]
    raise AssertionError(f"no {types} in 100 messages")


def hold(ws: WebSocketTestSession, context: str) -> None:
    start = {"purpose": "command", "sample_rate": 16000, "context": context}
    ws.send_json({"type": "audio.start", "payload": start})
    ws.send_bytes(b"\x00\x01")  # PCM is ignored: the recorded text is what "was said"
    ws.send_json({"type": "audio.end", "payload": {}})


def play_step_5(monkeypatch: pytest.MonkeyPatch, lang: str) -> list[Any]:
    """One full run on a fresh app; returns what is observable so runs can be compared."""
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_LANG", lang)
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(REPLAY_DIR / f"cp-4.{lang}.jsonl"))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    with TestClient(create_app(Settings(_env_file=None))) as c:  # pyright: ignore[reportCallIssue]
        hub: Hub = c.app.state.hub  # type: ignore[attr-defined]
        ports: Ports = c.app.state.hub.ports  # type: ignore[attr-defined]
        tg = cast(FakeTelegram, cast(Any, ports).telegram)

        def sent() -> list[Any]:
            return [x for x in tg.calls if x[0] != "is_chat_allowed"]

        with c.websocket_connect("/ws") as ws:
            hello = ws.receive_json()["payload"]
            assert NAME[lang] not in [t["name"] for t in hello["agents"]]
            hold(ws, "home")  # create
            draft = until(ws, "agent.draft")
            assert draft["spec"]["name"] == NAME[lang] and draft["understood"]["does"]
            ws.send_json({"type": "agent.create", "payload": {"draft_id": draft["draft_id"]}})
            agent_id = until(ws, "agent.created")["agent_id"]
            card = until(ws, "card.new")
            assert card["id"] == CARD and card["agent_id"] == agent_id
            item = until(ws, "item.upsert")  # the task that was already there
            assert item["agent_id"] == agent_id and item["card_id"] == CARD
            tile = next(t for t in until(ws, "agents")["agents"] if t["name"] == NAME[lang])
            assert tile["id"] == agent_id and tile["needs_you"] >= 1  # item (+ its card)
            assert card["status"] == "pending" and not sent()  # INV-1: nothing sent by a draft
            hold(ws, agent_id)  # edit: "no apologies"
            updates: list[dict[str, Any]] = []  # thinking, then pending: before the toast
            while (m := until(ws, "card.update", "agent.edited")) and "toast" not in m:
                updates.append(m)
            edited, upd = m, updates[-1]
            assert [u["status"] for u in updates] == ["thinking", "pending"]
            assert edited["card_id"] == CARD and edited["toast"]
            assert upd["id"] == CARD and upd["version"] > card["version"]
            assert upd["preview"] != card["preview"]
            assert upd["actions"][0]["text"] == upd["preview"]  # INV-8
            detail = c.portal.call(hub.book.get, agent_id)  # type: ignore[union-attr]
        assert detail is not None
        assert len(detail.history) == 1 and detail.history[0].summary == edited["toast"]
        assert not sent()  # the edit sent nothing either
        return [
            draft["spec"], tile["line"], card["preview"], upd["preview"], edited["toast"],
            detail.spec.rules,
        ]  # fmt: skip


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_cp4_demo_step_5_replays_three_times_the_same(
    monkeypatch: pytest.MonkeyPatch, lang: str
) -> None:  # tz: F19-1
    runs = [play_step_5(monkeypatch, lang) for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]
