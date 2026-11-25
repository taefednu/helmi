"""CP2 C1: items, agents and receipts live in SQLite and survive a restart (tz-v2 NF-4)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from nod.app import create_app
from nod.schemas import Item, Receipt
from nod.settings import Settings
from tests.test_gateway import Clock, Env, FakeIngest, recv

NOW = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)


def item(id_: str, state: str, updated: datetime, **kw: Any) -> Item:
    return Item.model_validate(
        {
            "id": id_, "agent_id": "errands", "title": f"Errand {id_}", "line": f"Line {id_}",
            "state": state, "was": "You asked.", "now": "Agent did this.",
            "updated_at": updated, **kw,
        }
    )  # fmt: skip


def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lang: str = "en") -> Settings:
    monkeypatch.setenv("NOD_MODE", "mock")
    monkeypatch.setenv("NOD_DB_PATH", str(tmp_path / "n.sqlite"))
    monkeypatch.setenv("NOD_EXPIRY_CHECK_SECONDS", "3600")
    monkeypatch.setenv("NOD_LANG", lang)
    return Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


def test_nf4_items_receipts_agents_survive_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    st, clock = settings(tmp_path, monkeypatch), Clock()
    app1 = create_app(st, clock)
    with TestClient(app1) as c1:
        env = Env(c1, app1.state.hub, clock, FakeIngest())
        hub = env.hub
        env.call(env.add)  # one pending inbox card
        rec = Receipt.model_validate(
            {"id": "r1", "card_id": "c1", "kind": "tg.message", "target": "Amal",
             "at": NOW, "text": "Sent text", "ref": "77", "read": True}
        )  # fmt: skip
        for it in (
            item("i1", "needs_you", NOW - timedelta(hours=1), with_="Alina"),
            item("i2", "done", NOW - timedelta(hours=2), receipt_id="r1"),
            item("i3", "done", NOW - timedelta(days=1)),  # done yesterday: not in hello
            item("i4", "working", NOW - timedelta(days=3)),  # open stays however old
        ):
            env.call(lambda it=it: hub.items.upsert(it))
        env.call(lambda: hub.receipts.add(rec))

    app2 = create_app(st, clock)  # restart: new Hub and Queue over the same database file
    with TestClient(app2) as c2:
        hub2 = app2.state.hub
        with c2.websocket_connect("/ws") as ws:
            h = recv(ws, "hello")["payload"]
        assert {i["id"] for i in h["items"]} == {"i1", "i2", "i4"}
        assert next(i for i in h["items"] if i["id"] == "i1")["with"] == "Alina"
        tiles = {t["id"]: t for t in h["agents"]}
        assert set(tiles) == {"inbox", "errands"}
        assert tiles["inbox"]["needs_you"] == 1 and tiles["errands"]["needs_you"] == 1
        assert tiles["errands"]["line"] == "Line i1"
        assert tiles["inbox"]["name"] == "Inbox" and tiles["errands"]["name"] == "Errands"
        got = c2.portal.call(lambda: hub2.receipts.get("r1"))  # pyright: ignore[reportOptionalMemberAccess]
        assert got is not None and got.text == "Sent text" and got.read is True
        by = c2.portal.call(lambda: hub2.items.by_agent("errands"))  # pyright: ignore[reportOptionalMemberAccess]
        assert [i.id for i in by] == ["i4", "i3", "i2", "i1"]  # oldest first


def test_agent_names_follow_lang(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(settings(tmp_path, monkeypatch, "ru"), Clock())
    with TestClient(app) as c, c.websocket_connect("/ws") as ws:
        h = recv(ws, "hello")["payload"]
    assert [t["name"] for t in h["agents"]] == ["Входящие", "Поручения"]
    assert [t["needs_you"] for t in h["agents"]] == [0, 0]
