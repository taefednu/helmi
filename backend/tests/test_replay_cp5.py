"""CP5 T2: demo path steps 5 and 6 (spec-v2 §4) on the cp-5 scenario; steps 1-4 on it are walked by
e2e_replay.py. Step 6 is the phone: the agent page of "Clients" shows the edit made by voice in
step 5, and the knowledge base on the Drive holds the deck that step 4 sends. Recorded scenario,
no model, nothing sent before a tap (INV-1)."""

import re
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from nod.adapters.fake import FakeTelegram
from nod.app import create_app
from nod.settings import Settings
from tests.test_phone import LOCAL, PUBLIC
from tests.test_replay_cp4 import NAME, REPLAY_DIR, hold, until

DECK = {"en": "Pitch deck.pdf", "ru": "Презентация.pdf"}


def play_step_6(monkeypatch: pytest.MonkeyPatch, lang: str) -> list[Any]:
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_LANG", lang)
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(REPLAY_DIR / f"cp-5.{lang}.jsonl"))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    monkeypatch.setenv("NOD_PUBLIC_URL", PUBLIC)
    app = create_app(Settings(_env_file=None))  # pyright: ignore[reportCallIssue]
    with TestClient(app, base_url=PUBLIC, client=("127.0.0.1", 50000)) as c:
        tg = cast(FakeTelegram, cast(Any, c.app.state.hub.ports).telegram)  # type: ignore[attr-defined]
        with c.websocket_connect("/ws") as ws:
            ws.receive_json()
            hold(ws, "home")
            draft = until(ws, "agent.draft")
            # Gate C repeat 2: no Telegram in replay; the recorded trial lets the glasses hire.
            trial: dict[str, Any] = draft.get("trial") or {}
            assert trial.get("count") == 4 and not draft.get("trial_error")
            # the draft of "Clients" is the Seller, not the Rookie (the recorded persona)
            assert draft["persona"]["avatar"]["kind"] == "hero"
            assert draft["persona"]["avatar"]["key"] == "seller"
            ws.send_json({"type": "agent.create", "payload": {"draft_id": draft["draft_id"]}})
            agent_id = until(ws, "agent.created")["agent_id"]
            hold(ws, agent_id)
            edited = until(ws, "agent.edited")
            until(ws, "card.update")
            until(ws, "card.update")
        # the phone, the real way: one-time link -> session cookie
        k = re.search(r"/m\?k=([\w-]+)", c.get("/m/link", headers=LOCAL).text)
        assert k is not None
        assert c.get(f"/m?k={k.group(1)}", follow_redirects=False).status_code == 303
        assert f'href="/m/agents/{agent_id}"' in c.get("/m").text  # P1 lists it, not first run
        tiles = c.get("/m/api/agents").json()
        assert NAME[lang] in [t["name"] for t in tiles]
        page = c.get(f"/m/api/agents/{agent_id}").json()
        spec = page["spec"]
        assert spec["display_mode"] in ("cards", "compact", "prompter")
        assert spec["instruction"] != draft["spec"]["instruction"]  # the edit is in
        assert edited["toast"] in spec["rules"] and len(spec["rules"]) > len(draft["spec"]["rules"])
        assert len(page["history"]) >= 1 and page["history"][0]["summary"] == edited["toast"]
        files = c.get("/m/api/files").json()
        assert [f["name"] for f in files] == [DECK[lang]] and files[0]["link"]
        assert 'id="files"' in c.get("/m/memory").text  # P6 shows the base, not "connect Google"
        assert not [x for x in tg.calls if x[0] != "is_chat_allowed"]  # nothing sent, no tap
        history = page["history"][0]["summary"]
        return [spec["instruction"], spec["rules"], spec["display_mode"], history, files[0]["name"]]


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_cp5_demo_step_6_phone_replays_three_times_the_same(
    monkeypatch: pytest.MonkeyPatch, lang: str
) -> None:  # tz: F19-1
    runs = [play_step_6(monkeypatch, lang) for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]
    assert runs[0][1], "the edit must be in the rules"
