# ruff: noqa: RUF001  # Cyrillic is the point of the language checks
"""F33: the interface language follows Telegram (glasses) and the browser (phone pages) until
the user picks one by hand; the factory answers in the language the agent was described in."""

import re
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from nod.db import OWNER_ID, open_db
from nod.gateway import Hub
from nod.langs import accept_lang, ui_lang_of
from nod.phone import require_signed_in
from tests.test_factory_v2 import ALL, builder, raw_json
from tests.test_factory_v2_api import U, world
from tests.test_gateway import recv
from tests.test_lang import login
from tests.test_phone import make as make_phone

CYR = re.compile("[А-Яа-я]")
RU = {"Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"}


def hub_of(c: TestClient) -> Hub:
    return cast(Hub, c.app.state.hub)  # type: ignore[attr-defined]


def test_codes_map_to_two_languages() -> None:
    assert [ui_lang_of(c) for c in ("ru", "ru-RU", "RU_ru", "uk", "en", "de", None)] == [
        "ru", "ru", "ru", "en", "en", "en", "en",
    ]  # fmt: skip
    assert accept_lang("ru-RU,ru;q=0.9") == "ru"
    assert accept_lang("de-DE,ru;q=0.5") == "en"  # an unsupported first language -> en
    assert accept_lang(None) is None and accept_lang("") is None and accept_lang("*") is None


def test_telegram_language_sets_the_glasses(tmp_path: Path) -> None:
    with make_phone(tmp_path, ui_lang="en") as c:
        login(c)
        with c.websocket_connect("/ws") as ws:
            assert recv(ws, "hello")["payload"]["status"]["lang"] == "en"
            c.portal.call(hub_of(c).adopt_lang, "ru")  # pyright: ignore[reportOptionalMemberAccess]
            assert recv(ws, "status")["payload"]["lang"] == "ru"
            assert recv(ws, "agents")["payload"]["agents"][0]["name"] == "Входящие"


def test_manual_choice_beats_telegram(tmp_path: Path) -> None:
    with make_phone(tmp_path, ui_lang="ru") as c:
        login(c)
        assert c.put("/m/api/lang", json={"lang": "en"}).status_code == 204
        c.portal.call(hub_of(c).adopt_lang, "ru")  # pyright: ignore[reportOptionalMemberAccess]
        assert hub_of(c).settings.ui_lang == "en"
        assert not CYR.search(c.get("/m/privacy", headers=RU).text)  # the browser too


def test_browser_language_drives_phone_pages_until_a_manual_choice(tmp_path: Path) -> None:
    with make_phone(tmp_path, ui_lang="en") as c:
        login(c)
        assert not CYR.search(c.get("/m/privacy").text)  # no header: the hub's language
        assert CYR.search(c.get("/m/privacy", headers=RU).text)
        assert c.put("/m/api/lang", json={"lang": "en"}).status_code == 204
        assert not CYR.search(c.get("/m/privacy", headers=RU).text)  # picked by hand: wins


async def test_an_unmarked_old_choice_is_forgotten_and_a_marked_one_stays(tmp_path: Path) -> None:
    path = tmp_path / "a.sqlite"
    conn = await open_db(path)
    await conn.execute("INSERT INTO users (id) VALUES ('u2')")
    for uid, k in (("u2", "lang"), ("u2", "lang_manual"), (OWNER_ID, "lang")):
        await conn.execute("INSERT INTO prefs (user_id, key, value) VALUES (?, ?, 'en')", (uid, k))
    await conn.commit()
    await conn.close()
    conn = await open_db(path)  # the migration runs on every open
    async with conn.execute("SELECT user_id FROM prefs WHERE key='lang'") as cur:
        assert [r[0] for r in await cur.fetchall()] == ["u2"]
    await conn.close()


async def test_russian_description_gets_russian_factory_texts_in_an_english_interface() -> None:
    c, hub = await world()
    app = cast(FastAPI, cast(Any, c)._transport.app)
    app.dependency_overrides[require_signed_in] = lambda: None
    hub.settings = hub.settings.model_copy(update={"ui_lang": "en"})
    body = raw_json("simple", ALL[:1], persona={"temper": "business", "role": "scout"})
    hub.ctl.builder = builder(body)
    r = await c.post(U + "start", json={"text": "агент для клиентов"})
    assert r.status_code == 200, r.text
    draft: dict[str, Any] = r.json()
    assert draft["lang"] == "ru"
    assert not draft["understood"]["calls"].startswith("I call you")
    fin = (await c.post(U + "finish", json={"draft": draft, "answers": []})).json()
    assert not fin["understood"]["calls"].startswith("I call you")
    hub.ctl.builder = builder(body)  # an English phrase keeps English
    en = (await c.post(U + "start", json={"text": "an agent for my clients, please"})).json()
    assert en["lang"] == "en" and en["understood"]["calls"].startswith("I call you")
