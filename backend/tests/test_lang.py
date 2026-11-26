# ruff: noqa: RUF001  # Cyrillic is the point of the language checks
"""F21-1: the interface language is switched from the phone and follows at runtime."""

import re
from pathlib import Path
from typing import cast

from fastapi.testclient import TestClient

from nod.app import create_app
from nod.memory import Memory
from nod.settings import Settings
from tests.test_gateway import recv
from tests.test_phone import Clock, cfg, issue
from tests.test_phone import make as make_phone
from tests.test_phone_agents import stub_agents

CYR = re.compile("[А-Яа-я]")


def login(c: TestClient) -> None:
    stub_agents(c)
    c.get(f"/m?k={issue(c)}")


# tz: F21-1
def test_put_lang_switches_pages_tiles_phrases_and_pushes_to_glasses(tmp_path: Path) -> None:
    with make_phone(tmp_path, ui_lang="en") as c:
        login(c)
        st = cast(Settings, c.app.state.settings)  # type: ignore[attr-defined]
        with c.websocket_connect("/ws") as ws:
            h = recv(ws, "hello")["payload"]
            assert h["status"]["lang"] == "en"
            assert [t["name"] for t in h["agents"]] == ["Inbox", "Errands"]
            assert not CYR.search(c.get("/m/privacy").text)

            assert c.put("/m/api/lang", json={"lang": "ru"}).status_code == 204

            assert recv(ws, "status")["payload"]["lang"] == "ru"  # the glasses are told
            names = [t["name"] for t in recv(ws, "agents")["payload"]["agents"]]
            assert names == ["Входящие", "Поручения"]
        assert st.ui_lang == "ru"
        assert CYR.search(c.get("/m/privacy").text)  # phone pages
        assert CYR.search(c.get("/m").text)
        assert cast(Memory, c.app.state.memory)._t["about"] == "Обо мне"  # pyright: ignore


def test_lang_survives_a_restart(tmp_path: Path) -> None:
    with make_phone(tmp_path, ui_lang="en") as c:
        login(c)
        assert c.put("/m/api/lang", json={"lang": "ru"}).status_code == 204
    app2 = create_app(cfg(tmp_path, ui_lang="en"), Clock())  # NOD_LANG is only the start value
    with TestClient(app2) as c2, c2.websocket_connect("/ws") as ws:
        h = recv(ws, "hello")["payload"]
    assert h["status"]["lang"] == "ru"
    assert [t["name"] for t in h["agents"]] == ["Входящие", "Поручения"]
    assert isinstance(app2.state.settings, Settings) and app2.state.settings.ui_lang == "ru"


def test_put_lang_is_guarded_and_validated(tmp_path: Path) -> None:
    with make_phone(tmp_path) as c:
        assert c.put("/m/api/lang", json={"lang": "ru"}).status_code == 401  # no session
        login(c)
        evil = {"Origin": "https://evil.example"}
        assert c.put("/m/api/lang", json={"lang": "ru"}, headers=evil).status_code == 403
        assert c.put("/m/api/lang", json={"lang": "de"}).status_code == 422
        assert c.app.state.settings.ui_lang == "en"  # type: ignore[attr-defined]
