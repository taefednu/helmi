# ruff: noqa: RUF001  # Cyrillic is the point of the language checks
"""Onboarding steps 1-4 (F29-1) and «What Helmi read today» (F27-4): render, elements, links."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nod.phone_pages import PRIVACY_MODES
from nod.phone_text import TEXT
from tests.test_phone import make
from tests.test_phone_pages import phone, set_tg

STEPS = range(1, 7)
ROUTES = ["/m/onboarding", *(f"/m/onboarding/{n}" for n in STEPS), "/m/seen"]


def hrefs(html: str) -> set[str]:
    return set(re.findall(r'href="(/m[^"#?]*)', html))


def known(c: TestClient, path: str) -> bool:
    """A link is fine when a page of this app answers it (the tg:// hop is a redirect)."""
    return c.get(path, follow_redirects=False).status_code in (200, 303, 302, 503)


def test_pages_need_the_session(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert all(c.get(p).status_code == 401 for p in ROUTES)


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_every_step_renders_in_both_languages_with_its_links(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        for connected in (False, True):
            set_tg(c, "connected" if connected else "login")
            for path in ROUTES:
                html = c.get(path).text
                assert html.startswith("<!doctype html>") and f'lang="{lang}"' in html, path
                assert "KeyError" not in html, path
                cyr = re.search("[а-яА-ЯёЁ]", html.replace("Dina", ""))
                assert (cyr is not None) == (lang == "ru"), path
                for link in hrefs(html):
                    assert known(c, link), (path, link)
        for n in STEPS:  # progress bar: 6 segments, n of them on; the way back; the step label
            html = c.get(f"/m/onboarding/{n}").text
            assert html.count("<i class=") == 6
            assert len(re.findall(r'<i class="on">', html)) == n
            assert x["onb_step"].format(n=n, total=6) in html
            assert f'href="/m/onboarding/{n - 1}"' in html if n > 1 else 'href="/m"' in html
    finally:
        c.__exit__(None, None, None)


def test_step1_button_depends_on_telegram_state(tmp_path: Path) -> None:
    x = TEXT["en"]
    c = phone(tmp_path)
    try:
        set_tg(c, "login")
        html = c.get("/m/onboarding/1").text
        assert x["onb1_open"] in html and "/m/telegram/open" in html and "/m/telegram" in html
        assert x["onb1_qr"] in html and "/m/onboarding/2" not in html
        assert all(x[k] in html for k in ("onb1_do1", "onb1_do2", "onb1_no1", "onb1_no2"))
        set_tg(c, "connected")
        html = c.get("/m/onboarding/1").text
        assert x["onb1_done"] in html and 'href="/m/onboarding/2"' in html
        assert x["onb1_open"] not in html
    finally:
        c.__exit__(None, None, None)


def test_step2_has_all_four_modes_and_calls_the_privacy_contract(tmp_path: Path) -> None:
    x = TEXT["ru"]
    c = phone(tmp_path, ui_lang="ru")
    try:
        html = c.get("/m/onboarding/2").text
    finally:
        c.__exit__(None, None, None)
    for m in PRIVACY_MODES:
        assert f'data-mode="{m}"' in html
        assert x["onb_m_" + m] in html and x["onb_m_" + m + "_sub"] in html
    for url in ("/m/api/privacy", "/m/api/privacy/folders"):
        assert url in html
    assert x["onb_api_soon"] in html  # the honest «soon» for a server without the routes
    assert 'href="/m/exclusions"' in html and 'href="/m/onboarding/3"' in html


def test_steps_3_and_4_content_and_exits(tmp_path: Path) -> None:
    x = TEXT["en"]
    c = phone(tmp_path)
    try:
        s3 = c.get("/m/onboarding/3").text
        s4 = c.get("/m/onboarding/4").text
        s5 = c.get("/m/onboarding/5").text
        s6 = c.get("/m/onboarding/6").text
    finally:
        c.__exit__(None, None, None)
    assert all(x[k] in s3 for k in ("onb3_inbox", "onb3_errands", "onb3_prev", "onb3_act"))
    assert 'href="/m/onboarding/4"' in s3
    assert 'href="/m/agents/new"' in s4 and 'href="/m/onboarding/5"' in s4  # P2, and «Skip»
    assert x["skip"] in s4 and x["onb4_ex"] in s4
    assert x["soon_info"] not in s5 and 'href="/m/onboarding/6"' in s5  # built since F29-2
    assert 'href="/m"' in s6 and x["onb6_h"] in s6


def test_the_start_page_resumes_only_without_a_step(tmp_path: Path) -> None:
    c = phone(tmp_path)
    try:
        assert "const RESUME = true" in c.get("/m/onboarding").text
        assert "const RESUME = false" in c.get("/m/onboarding/1").text
        assert 'href="/m/onboarding"' in c.get("/m").text  # entry on the first-run page
    finally:
        c.__exit__(None, None, None)


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_seen_page_uses_the_contract_and_links_on(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        html = c.get("/m/seen").text
        privacy = c.get("/m/privacy").text
    finally:
        c.__exit__(None, None, None)
    for k in ("seen_h", "seen_lead", "seen_read", "seen_not", "seen_never", "seen_note"):
        assert x[k] in html
    for url in ("/m/api/privacy/seen", "/m/api/pause", "/stop-reading"):
        assert url in html
    assert 'href="/m/onboarding/2"' in html and 'href="/m"' in html  # change the mode; back
    assert 'href="/m/seen"' in privacy  # reachable from the privacy page


def test_open_texts_line_keeps_the_button_in_the_same_row(tmp_path: Path) -> None:
    """Gate A P3: «Open errands with text: N · Erase» wrapped the button away at 390 px."""
    c = phone(tmp_path)
    try:
        html = c.get("/m/privacy").text
    finally:
        c.__exit__(None, None, None)
    row = re.search(r'<div class="card row"><span id="open-n">.*?</button></div>', html, re.S)
    assert row is not None and 'id="erase"' in row[0] and "white-space:nowrap" in row[0]
    assert 'class="out small" id="erase"' in row[0]  # an outline, not a fill among the text


def test_privacy_page_order_link_first_then_answers_then_off_then_the_danger_zone(
    tmp_path: Path,
) -> None:
    """Critic 29.11 #7."""
    x = TEXT["en"]
    c = phone(tmp_path)
    try:
        html = c.get("/m/privacy").text
    finally:
        c.__exit__(None, None, None)
    order = [html.index(m) for m in ('href="/m/seen"', x["p_read_h"], x["p_off_h"], x["p_danger"])]
    assert order == sorted(order) and html.index('id="erase"') > html.index(x["p_danger"])
    assert all(f'href="{h}"' in html for h in ("/m/exclusions", "/m/telegram"))


# tz: F29-2
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_step5_page_has_the_stats_toggles_and_the_api(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        html = c.get("/m/onboarding/5").text
    finally:
        c.__exit__(None, None, None)
    assert x["onb5_sub"] in html and x["onb5_who"] in html and x["onb5_note"] in html
    assert all(x[f"onb5_n{i}"] in html and f'id="n{i}"' in html for i in (1, 2, 3))
    assert 'id="sugg"' in html and "/m/api/onboarding/first-minute" in html
    assert 'href="/m/onboarding/6"' in html  # «Next» works without any agent
    assert "const HEAD" in html and "const CTA_ON" in html
    assert x["onb5_off"] in html  # no Telegram, no numbers: said, not faked
    assert (
        x["onb5_fail"] in html and 'detail === "telegram_off"' in html
    )  # other 503: not «connect»
    assert x["onb5_fail"] != x["onb5_off"]
    assert ">47<" not in html  # the numbers of the design are not in the page


# tz: F29-3
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_step6_pro_has_no_payment_only_the_beta(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        html = c.get("/m/onboarding/6").text
    finally:
        c.__exit__(None, None, None)
    for k in ("onb6_free", "onb6_pro", "onb6_free_price", "onb6_pro_price", "onb6_beta"):
        assert x[k] in html
    assert x["onb6_pro_list"].split("\n")[0] in html and x["onb6_free_list"].split("\n")[0] in html
    assert x["onb6_cta"] in html
    assert hrefs(html) == {"/m", "/m/onboarding/5"}  # one button goes home, «back» to step 5
    low = html.lower()
    assert "<form" not in low and "<input" not in low and 'method="post"' not in low
    assert "stripe" not in low and "checkout" not in low and "/pay" not in low
    assert "fetch(" not in html  # nothing is sent anywhere from this page


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_onboarding_dead_ends_and_small_defects_of_critic_29(tmp_path: Path, lang: str) -> None:
    """#8: step 5 without Telegram offers «Connect» and «Skip» and hides «Next»; the step 4
    bubble is not cut; each Pro feature is its own line with a tick."""
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    try:
        s4, s5, s6 = (c.get(f"/m/onboarding/{n}").text for n in (4, 5, 6))
    finally:
        c.__exit__(None, None, None)
    off = s5.split('id="off"')[1].split("</div></div>")[0] if 'id="off"' in s5 else ""
    assert x["onb5_off"] in off and 'href="/m/telegram"' in off and x["skip"] in off
    assert '$("go").hidden = off' in s5
    assert "16px 16px 16px 4px" in s4 and "16px 16px 4px 16px" not in s4
    assert s6.count('class="o-ls"') >= 7 and " · " not in s6.split("o-plan")[-1].split("</div>")[0]


def test_telegram_login_during_onboarding_returns_to_it() -> None:
    """Live 29.11: after the Telegram login the phone landed on /m, the onboarding was lost."""
    from nod.phone_pages import telegram_page

    html = telegram_page("ru", connected=False)
    assert "STEPS_ONB = 6" in html
    assert 'go("/m/onboarding", true)' in html


def test_onb5_script_ids_exist_in_markup() -> None:
    """Live 29.11: the script wrote into a removed #h and died before the numbers were shown."""
    from nod.phone_pages import _onb5  # pyright: ignore[reportPrivateUsage]

    body, js = _onb5(TEXT["ru"])
    ids = set(re.findall(r'id="([^"]+)"', body))
    used = set(re.findall(r'\$\("([^"]+)"\)', js))
    missing = {i for i in used - ids if f'if ($("{i}"))' not in js}
    assert not missing, missing
