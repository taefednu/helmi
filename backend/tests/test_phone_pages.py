# ruff: noqa: RUF001  # Cyrillic is the point of the language checks
"""Phone pages (phone-ux-v2 P1, P4, P5, P7, exclusions): text, statuses, language, 2FA."""

import json
import logging
import re
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from nod.adapters.fake import FakeDrive
from nod.adapters.telegram import TelegramLink
from nod.google_auth import SCOPES
from nod.phone_pages import _tile_line  # pyright: ignore[reportPrivateUsage]
from nod.phone_text import TEXT
from tests.fake_tg import FakeTg
from tests.test_live import msg
from tests.test_phone import issue, make
from tests.test_phone_agents import stub_agents
from tests.test_series import Series
from tests.test_series import make_series as make_series

PAGES = [
    "/m",
    "/m/agents/new",
    "/m/connections",
    "/m/telegram",
    "/m/exclusions",
    "/m/privacy",
    "/m/memory",
]


def phone(tmp_path: Path, ui_lang: str = "en") -> TestClient:
    c = make(tmp_path, ui_lang=ui_lang)
    c.__enter__()
    stub_agents(c)  # P1 lists agents from /m/api/agents
    c.get(f"/m?k={issue(c)}")
    return c


def set_tg(c: TestClient, state: str) -> None:
    c.app.state.tg_link.state = state  # type: ignore[attr-defined]


def test_every_page_needs_the_session(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert all(c.get(p).status_code == 401 for p in PAGES)
        assert c.post("/m/api/telegram/password", json={"password": "x"}).status_code == 401
        assert c.get("/m/api/telegram/state").status_code == 401


def google_on(tmp_path: Path) -> None:
    (tmp_path / "secrets").mkdir(exist_ok=True)
    (tmp_path / "secrets" / "google_token.json").write_text("{}")  # the page only checks presence


# tz: F21-1
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_every_phone_page_renders_in_both_languages(tmp_path: Path, lang: str) -> None:
    assert TEXT["en"].keys() == TEXT["ru"].keys()  # no key missing in either language
    google_on(tmp_path)  # the memory page with its «Files» block (button, drop zone, script)
    c = phone(tmp_path, ui_lang=lang)
    try:
        pages = {p: c.get(p).text for p in PAGES}
        set_tg(c, "connected")
        pages |= {p + "+tg": c.get(p).text for p in PAGES}
    finally:
        c.__exit__(None, None, None)
    for name, html in pages.items():
        assert html.startswith("<!doctype html>") and f'lang="{lang}"' in html, name
        assert "KeyError" not in html and "{n}" not in html, name
        cyr = re.search("[а-яА-ЯёЁ]", html.replace("Русский", ""))  # the switch: own tongue
        assert (cyr is not None) == (lang == "ru"), name  # en page has no Cyrillic


# tz: F1-1
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_telegram_page_says_what_it_does_before_the_button(tmp_path: Path, lang: str) -> None:
    with phone(tmp_path, ui_lang=lang) as c:
        html = c.get("/m/telegram").text
    x = TEXT[lang]
    button = html.index(x["open_tg"])
    for k in ("tg_lead", "does", "doesnt"):
        assert html.index(x[k]) < button
    assert 'href="/m/telegram/open"' in html and x["show_qr"] in html


# tz: F15-1
def test_connections_statuses_are_real_and_unready_items_are_not_clickable(
    tmp_path: Path,
) -> None:
    x = TEXT["en"]
    with phone(tmp_path, ui_lang="en") as c:
        off = c.get("/m/connections").text
        assert off.count(x["off"]) == 1 and x["on"] not in off  # Telegram off, Google not linked
        assert 'href="/google/start"' in off
        tok = tmp_path / "secrets" / "google_token.json"
        tok.parent.mkdir()
        tok.write_text("{}")
        set_tg(c, "connected")
        on = c.get("/m/connections").text
        # a token from before Gmail was asked for: Gmail says «reconnect», the same sign-in fixes it
        assert on.count(x["on"]) == 2 and x["off"] not in on
        assert x["gmail_reconnect"] in on and "/google/start" in on
        tok.write_text(json.dumps({"scope": " ".join(SCOPES)}))
        on = c.get("/m/connections").text
        assert on.count(x["on"]) == 3 and "/google/start" not in on  # Telegram, Google, Gmail
        # Notion, own MCP: greyed «soon», no link, no connect button
        soon = re.findall(r'<details class="card grey">(.*?)</details>', on, re.S)
        assert len(soon) == 2 and all(x["soon"] in s and "href" not in s for s in soon)
        assert all(x[k] in "".join(soon) for k in ("notion", "mcp"))
        assert x["web"] not in "".join(soon) and f"● {x['web_on']}" in on  # F15: web search on
        assert on.count("<button") == 1  # only the pairing form; no «soon» item is a button


# tz: F15-1
def test_main_page_unready_parts_are_greyed_and_first_run_shows_steps(tmp_path: Path) -> None:
    x = TEXT["en"]
    with phone(tmp_path, ui_lang="en") as c:
        first = c.get("/m").text
        assert x["step1"] in first and x["step3"] in first and 'class="pause"' not in first
        set_tg(c, "connected")
        main = c.get("/m").text
    assert main.count('class="pause"') == 2 and "Inbox" in main  # one switch per agent
    assert f'<a class="hm-new" href="/m/agents/new">{x["new_agent"]}</a>' in main
    assert "Templates" not in main and "Шаблон" not in main


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_home_tiles_are_one_line_and_the_bottom_is_compact(tmp_path: Path, lang: str) -> None:
    """Critic 29.11 #4: a tile has one caption, the language sits in one folded line, and the
    «learned recently» card is not an empty button."""
    x = TEXT[lang]
    with phone(tmp_path, ui_lang=lang) as c:
        set_tg(c, "connected")
        main = c.get("/m").text
    assert "2 waiting" in main and "<br><small" not in main  # the stub tiles wait for the user
    assert _tile_line(x, {"line": "All quiet", "needs_you": 0}) == x["tile_idle"]
    assert _tile_line(x, {"line": "x", "needs_you": 0, "paused": True}) == x["paused"]
    assert '<details class="ag-f"><summary><span>' + x["lang_label"] in main
    assert 'href="/m/memory"><span>' + x["mem_recent"] not in main  # no facts: no card
    assert "text-overflow:ellipsis" in main


# tz: F16-2
def test_exclusions_page_calls_the_chat_and_rule_api(tmp_path: Path) -> None:
    with phone(tmp_path, ui_lang="en") as c:
        html = c.get("/m/exclusions").text
    assert "/m/api/chats?q=" in html and "/rule" in html and TEXT["en"]["excl_off"] in html
    assert 'type="search"' in html


# tz: F1-4
def test_2fa_password_goes_to_telegram_and_never_to_a_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeTg()
    fake.password = "s3cret-pw"
    with phone(tmp_path) as c:
        link = TelegramLink(fake)
        link.state = "password"
        c.app.state.hub.link = link  # type: ignore[attr-defined]
        assert c.get("/m/api/telegram/state").json() == {"state": "password"}
        bad = c.post("/m/api/telegram/password", json={"password": "s3cret-wrong"})
        assert bad.status_code == 400 and "s3cret" not in bad.text
        ok = c.post("/m/api/telegram/password", json={"password": "s3cret-pw"})
        assert ok.status_code == 204 and link.connected
    assert "s3cret" not in caplog.text


# tz: F1-5
def test_reconnecting_telegram_does_not_duplicate_subscriptions(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    link = cast("TelegramLink", s.client.app.state.tg_link)  # type: ignore[attr-defined]
    for _ in range(2):  # a repeated sign-in event, then a full restart of the link
        s.client.portal.call(link.start)  # pyright: ignore[reportOptionalMemberAccess]
    assert len(s.tg.handlers) == 1 and len(s.tg.typing_handlers) == 1
    s.deliver(msg(msg_id=1, text="hi"))
    s.clock.t = 30
    s.close()
    assert len(s.queue()) == 1  # one message, one card


def seed_fact(
    tmp_path: Path, fid: str, section: str = "style", text: str = "writes short", title: str = ""
) -> None:
    db = sqlite3.connect(tmp_path / "nod.sqlite")
    db.execute(
        "INSERT INTO memory_facts (user_id, id, section, text, source, status, created_at, title) "
        "VALUES ('u1', ?, ?, ?, 'chat', 'proposed', '2026-11-26T10:00:00+00:00', ?)",
        (fid, section, text, title),
    )
    db.commit()
    db.close()


# tz: F13-4
def test_memory_page_lists_proposed_facts_and_the_kb_card_links_to_it(tmp_path: Path) -> None:
    x = TEXT["en"]
    with phone(tmp_path) as c:
        set_tg(c, "connected")
        assert x["mem_none"] in c.get("/m/memory").text
        seed_fact(tmp_path, "f1", text="writes <short>", title="Sam <b>")
        page = c.get("/m/memory").text
        assert "writes &lt;short&gt;" in page and 'data-fact="f1"' in page  # escaped
        assert "Sam &lt;b&gt;" in page  # where it came from, escaped
        assert x["mem_recent"] in page and x["mem_connect"] in page  # no Google yet
        card = re.search(
            r'<a class="card row" href="/m/memory"><span>[^<]*</span>(.*?)</a>', c.get("/m").text
        )
        assert card is not None and ">1<" in card.group(1)  # the badge


def test_tapping_yes_appends_to_drive_once_and_no_writes_nothing(tmp_path: Path) -> None:
    with phone(tmp_path) as c:
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        seed_fact(tmp_path, "yes", "style", "writes short")
        seed_fact(tmp_path, "no", "style", "likes emoji")
        assert c.post("/m/api/facts/no/reject").status_code == 204
        assert not drive.calls and "likes emoji" not in c.get("/m/memory").text  # ✗: no write
        assert c.post("/m/api/facts/yes/confirm").status_code == 204
        assert c.post("/m/api/facts/yes/confirm").status_code == 204  # a double tap
        texts = [f["text"] for f in drive.files.values()]
        assert sum(t.count("- writes short") for t in texts) == 1
        assert not any("likes emoji" in t for t in texts)
        assert c.post("/m/api/facts/nope/confirm").status_code == 404
        assert c.post("/m/api/facts/no/confirm").status_code == 404  # rejected stays rejected
        assert "writes short" not in c.get("/m/memory").text


def test_fact_api_needs_the_session(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert c.post("/m/api/facts/x/confirm").status_code == 401
        assert c.post("/m/api/facts/x/reject").status_code == 401


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_memory_page_has_no_developer_text_no_ascii_tree_and_folds_the_ai_block(
    tmp_path: Path, lang: str
) -> None:
    """Critic 29.11 #3: no tunnel, no `tools/tunnel.sh`; the keys sit in a closed <details>."""
    google_on(tmp_path)
    c = phone(tmp_path, ui_lang=lang)
    try:
        page = c.get("/m/memory").text
    finally:
        c.__exit__(None, None, None)
    assert "tunnel" not in page and "├" not in page and "└" not in page
    assert "Bearer" in page and re.search(r'<details class="ag-f" id="ai">', page)
    assert 'id="ai" open' not in page
    assert page.index('id="ai"') > page.index(TEXT[lang]["mem_recent"])  # the folded block is last
    tmp2 = tmp_path / "no-tunnel"
    tmp2.mkdir()
    google_on(tmp2)
    c = make(tmp2, ui_lang=lang, public_url="")
    c.__enter__()
    try:
        stub_agents(c)
        c.get(f"/m?k={issue(c)}")
        bare = c.get("/m/memory").text
    finally:
        c.__exit__(None, None, None)
    assert 'id="ai"' not in bare and 'id="mk"' not in bare and "tunnel" not in bare


# tz: F21-1
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_key_form_and_shown_key_are_styled_and_copyable(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        page = c.get("/m/memory").text
    finally:
        c.__exit__(None, None, None)
    assert '<input id="lbl" type="text"' in page  # the dark theme styles only type=text
    assert f'placeholder="{x["ai_label"]}"' in page and "white-space:nowrap" in page
    assert '<pre id="made" class="pre" hidden>' in page  # wraps; the page keeps its width
    assert f'id="cp" class="ghost" hidden>{x["ai_copy"]}' in page
    assert x["ai_copied"] in page and "navigator.clipboard" in page
    assert 'className = "small danger"' in page  # «Revoke» is not the green main button
    assert "toLocaleDateString(LANG" in page and "slice(0, 10)" not in page


# tz: F21-1
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_bottom_menu_is_agents_privacy_memory_connections(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        set_tg(c, "connected")
        nav = re.search(r"<nav[^>]*>(.*?)</nav>", c.get("/m").text)
    finally:
        c.__exit__(None, None, None)
    assert nav is not None
    labels = re.findall(r">([^<]+)</a>", nav.group(1))
    assert labels == [x["nav_agents"], x["nav_privacy"], x["nav_memory"], x["nav_connections"]]


def test_main_page_shows_the_tile_character_and_png_route_checks_key_and_size(
    tmp_path: Path,
) -> None:
    from nod.phone_pages import character_of

    assert character_of("x", "generic", None, "owl") == "owl"
    assert character_of("inbox", "inbox", None, None) == "postman"
    with phone(tmp_path) as c:
        assert c.get("/m/characters/owl.png?size=128").status_code == 200
        assert c.get("/m/characters/owl.png").status_code == 200
        for bad in ("/m/characters/owl.png?size=32", "/m/characters/owl.png?size=7",
                    "/m/characters/zzz.png", "/m/characters/rookie.png?size=../96"):  # fmt: skip
            assert c.get(bad).status_code in (404, 422), bad
        assert c.get("/m/characters/owl.png?size=32").status_code == 404


def test_phone_characters_are_green_not_grey(tmp_path: Path) -> None:
    import io

    from PIL import Image, ImageChops

    with phone(tmp_path) as c:
        im = Image.open(io.BytesIO(c.get("/m/characters/owl.png").content)).convert("RGB")
    r, g, _ = im.split()
    assert ImageChops.subtract(g, r).getbbox() is not None  # green outshines red: tinted, not grey


@pytest.mark.parametrize("page", ["/m/telegram", "/m/onboarding/1"])
def test_plugin_hides_the_telegram_app_button_its_tg_redirect_cannot_open(
    tmp_path: Path, page: str
) -> None:
    with phone(tmp_path) as c:
        html = c.get(page).text
    link = html.index('href="/m/telegram/open"')
    hide = html.index('a[href$="/telegram/open"]')
    assert html.index("window.helmi", hide - 80) < hide  # only in the plugin
    assert hide > link  # the script runs after the button exists
    assert "a.remove()" in html[hide:]


# google connected, no folder yet (Drive was refused): a button, never «connect Google»
def test_memory_page_offers_to_create_the_folder_when_google_is_connected(tmp_path: Path) -> None:
    x = TEXT["en"]
    google_on(tmp_path)
    with phone(tmp_path) as c:
        page = c.get("/m/memory").text
        assert x["mem_create"] in page and 'id="mkdir"' in page and "/google/start" in page
        assert x["files_off"] not in page and x["mem_connect"] not in page


def test_create_folder_runs_ensure_and_the_page_then_shows_the_tree(tmp_path: Path) -> None:
    x = TEXT["en"]
    google_on(tmp_path)
    with phone(tmp_path) as c:
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        assert c.post("/m/api/memory/ensure").status_code == 204
        assert any(n == "create_folder" for n, _ in drive.calls)
        assert x["mem_create"] not in c.get("/m/memory").text


def test_create_folder_says_why_when_drive_refuses(tmp_path: Path) -> None:
    from nod.adapters.ports import PortNotConnected

    google_on(tmp_path)
    with phone(tmp_path, "ru") as c:
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]

        async def refuse(name: str, parent: str | None = None) -> str:
            raise PortNotConnected("403")

        drive.create_folder = refuse  # type: ignore[method-assign]
        r = c.post("/m/api/memory/ensure")
        assert r.status_code == 409 and r.json()["detail"] == TEXT["ru"]["files_drive"]
        assert c.get("/m/api/files").json()["detail"] == TEXT["ru"]["files_drive"]
