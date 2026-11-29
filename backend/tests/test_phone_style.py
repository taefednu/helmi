# ruff: noqa: RUF001  # the back arrow
"""One look for every phone page (T09): v3 tokens, no Google fonts, a way back, the menu."""

import re
from pathlib import Path

import pytest

from nod.phone_text import TEXT
from tests.test_phone import LOCAL
from tests.test_phone_agents import phone

PAGES = (
    "/m", "/m/agents/new", "/m/agents/inbox", "/m/agents/clients", "/m/agents/nope",
    "/m/connections", "/m/memory", "/m/telegram", "/m/exclusions", "/m/privacy", "/m/seen",
    "/m/onboarding", *(f"/m/onboarding/{n}" for n in range(1, 7)),
    "/m/share/clients", "/m/chain/nope", "/m/import/nope", "/m?k=bad",
)  # fmt: skip
NO_MENU = ("/m/onboarding",)  # the onboarding flow has its own progress bar and back link


def pages(tmp_path: Path, lang: str) -> dict[str, str]:
    with phone(tmp_path, lang) as c:
        got = {p: c.get(p).text for p in PAGES}
        got["/m/link"] = c.get("/m/link", headers=LOCAL).text
        c.cookies.clear()
        got["no session"] = c.get("/m").text
    return got


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_every_phone_page_has_one_look_a_way_back_and_the_menu(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    ways = [f"‹ {x[k]}</a>" for k in ("back", "home_link", "ag_back", "onb_back")]
    got = pages(tmp_path, lang)
    assert len(got) == len(PAGES) + 2
    for name, html in got.items():
        assert not re.search("2bc952", html, re.I), name
        assert "fonts.googleapis" not in html and "@import" not in html, name
        if name != "/m":
            assert any(w in html for w in ways), name
        if not name.startswith(NO_MENU):
            menu = re.search(r"<nav[^>]*>(.*?)</nav>", html)
            if menu:  # error pages carry a «to the home page» link instead of the menu
                assert '<a href="/m"' in menu[1], name
    assert all(
        x[k] in got["/m"] for k in ("nav_agents", "nav_privacy", "nav_memory", "nav_connections")
    )
    assert '<a href="/m"' in re.search(r"<nav[^>]*>(.*?)</nav>", got["/m"])[1]  # type: ignore[index]
    assert x["home_link"] in got["/m?k=bad"] and x["home_link"] in got["no session"]


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_tab_bar_has_four_links_one_lit_and_the_code_field_is_styled(
    tmp_path: Path, lang: str
) -> None:
    got = pages(tmp_path, lang)
    css = got["/m"].split("<style>")[1].split("</style>")[0]
    assert "nav{position:fixed" in css and "bottom:0" in css and "safe-area-inset-bottom" in css
    assert "body:has(nav)" in css and "input.code{" in css
    for name, html in got.items():
        menu = re.search(r"<nav[^>]*>(.*?)</nav>", html)
        if name.startswith(NO_MENU) or not menu:
            continue
        assert len(re.findall(r"<a href=", menu[1])) == 4, name
        assert len(re.findall(r"<svg", menu[1])) == 4, name
        assert menu[1].count("class=on") == 1, name
    assert re.search(r'<input id="pc" class="code" inputmode="numeric"', got["/m/connections"])


def test_hidden_wins_over_the_button_classes(tmp_path: Path) -> None:
    """`.o-btn{display:block}` outranked `[hidden]` and showed the second button on Import."""
    with phone(tmp_path, "en") as c:
        css = c.get("/m").text.split("<style>")[1].split("</style>")[0]
    assert "[hidden]{display:none!important}" in css
