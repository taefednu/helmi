"""R2: demo path step 4 (spec-v2 §4). Step 4: a due promise "I'll send the deck tomorrow" is an
errand card with the Drive file and "Send it?"; the tap sends the link through the fake adapter."""

from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from nod.adapters.fake import FakeTelegram
from nod.app import create_app
from nod.executor import Ports
from nod.settings import Settings

REPLAY_DIR = Path(__file__).resolve().parents[2] / "tools" / "replay"
ASK = {"en": "Send it?", "ru": "Отправить?"}
SENT = {"en": "Link sent to Amal", "ru": "Ссылка отправлена: Amal"}  # the user's own language


def approve(ws: Any, card: dict[str, Any]) -> None:
    ws.send_json(
        {
            "type": "card.decide",
            "payload": {"card_id": card["id"], "decision": "approve", "version": card["version"]},
        }
    )


def play_step_4(monkeypatch: pytest.MonkeyPatch, lang: str) -> list[Any]:
    """One full run on a fresh app; returns what is observable so runs can be compared."""
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_LANG", lang)
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(REPLAY_DIR / f"cp-3.{lang}.jsonl"))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    seen: list[Any] = []
    with TestClient(create_app(Settings(_env_file=None))) as c:  # pyright: ignore[reportCallIssue]
        ports: Ports = c.app.state.hub.ports  # type: ignore[attr-defined]
        tg = cast(FakeTelegram, cast(Any, ports).telegram)
        with c.websocket_connect("/ws") as ws:
            hello = ws.receive_json()["payload"]
            items = {i["id"]: i for i in hello["items"]}
            assert set(items) == {"item-alina", "item-amal-deck"}
            promise = items["item-amal-deck"]
            assert promise["state"] == "needs_you" and promise["ask"] == ASK[lang]
            card = next(q for q in hello["queue"] if q["id"] == promise["card_id"])
            assert card["from"] == "Amal" and card["agent_id"] == "errands"
            assert [a["kind"] for a in card["actions"]] == ["tg.send_link"]
            sends = [c_ for c_ in tg.calls if c_[0] == "send_link"]
            assert not sends  # F9-5 / INV-1: the pending card sent nothing
            approve(ws, card)
            got: dict[str, dict[str, Any]] = {}
            while "card.done" not in got or "end" not in got:
                m = ws.receive_json()
                if m["type"] == "card.done":
                    got["card.done"] = m["payload"]
                if m["type"] == "item.upsert" and m["payload"]["state"] == "done":
                    got["end"] = m["payload"]
            done, end = got["card.done"], got["end"]
            assert done["summary"] == [SENT[lang]]
            assert (end.get("card_id"), end.get("ask")) == (None, None)
            assert end["receipt_id"] == done["receipt_id"]
            seen = [card["gist"], done["summary"], end["line"], end["now"]]
        # exactly one send, to Amal's chat, with the Drive link
        seen.append(tg.calls)
        assert [(c_[0], c_[1][0]) for c_ in tg.calls if c_[0] != "is_chat_allowed"] == [
            ("send_link", "100200300")
        ]
    return seen


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_r2_demo_step_4_replays_three_times_the_same(
    monkeypatch: pytest.MonkeyPatch, lang: str
) -> None:  # tz: F19-1
    runs = [play_step_4(monkeypatch, lang) for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]
