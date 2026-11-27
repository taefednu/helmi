"""F30-4 in replay (gate C repeat 3): a scenario record without a recorded trial stays unhireable on
the server too, not only on the glasses. The recorded trial is what marks a draft as tried."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nod.app import create_app
from nod.settings import Settings
from tests.test_replay_cp4 import REPLAY_DIR, hold


def test_replay_record_without_trial_cannot_be_hired(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    lines = (REPLAY_DIR / "cp-5.en.jsonl").read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    for line in lines:
        if line.strip():
            rec = json.loads(line)
            rec.pop("trial", None)
            line = json.dumps(rec, ensure_ascii=False)
        out.append(line)
    scen = tmp_path / "no-trial.jsonl"
    scen.write_text("\n".join(out) + "\n", encoding="utf-8")
    monkeypatch.setenv("NOD_MODE", "replay")
    monkeypatch.setenv("NOD_LANG", "en")
    monkeypatch.setenv("NOD_DB_PATH", ":memory:")
    monkeypatch.setenv("NOD_REPLAY_SCENARIO", str(scen))
    monkeypatch.setenv("NOD_REPLAY_TIME_SCALE", "0")
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    app = create_app(Settings(_env_file=None))  # pyright: ignore[reportCallIssue]
    with TestClient(app) as c, c.websocket_connect("/ws") as ws:
        ws.receive_json()
        hold(ws, "home")
        draft = None
        for _ in range(100):
            m = ws.receive_json()
            if m["type"] == "agent.draft":
                draft = m["payload"]
                break
        assert draft is not None and draft.get("trial_error") and not draft.get("trial")
        ws.send_json({"type": "agent.create", "payload": {"draft_id": draft["draft_id"]}})
        for _ in range(100):
            m = ws.receive_json()
            assert m["type"] != "agent.created"
            if m["type"] == "error":
                assert m["payload"]["code"] == "trial_required"
                break
