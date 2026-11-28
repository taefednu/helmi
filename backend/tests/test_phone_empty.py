# Cyrillic is the point of the language checks
"""T13: empty states and honest stubs of the phone pages (pure renders, no server)."""

import json
import re
from typing import Any

import pytest

from nod.phone_agents import agent_page
from nod.phone_pages import exclusions_page, main_page, onboarding_page, seen_page
from nod.phone_pages_c import chain_page, share_page
from nod.phone_text import TEXT
from tests.test_phone_agents import detail

LANGS = ["ru", "en"]


def pages(lang: str) -> dict[str, tuple[str, str]]:
    """page -> (html, the text of its empty state)."""
    x = TEXT[lang]
    chain: dict[str, Any] = {"steps": []}
    no_rules = detail(spec={**detail()["spec"], "rules": []})
    return {
        "exclusions": (exclusions_page(lang), x["excl_none"]),
        "agent rules": (agent_page(lang, no_rules), x["rules_none"]),
        "seen": (seen_page(lang), x["seen_off_none"]),
        "onb5": (onboarding_page(lang, 5), x["onb5_none"]),
        "chain": (chain_page(lang, chain), x["chain_none"]),
    }  # fmt: skip


@pytest.mark.parametrize("lang", LANGS)
def test_every_page_with_empty_data_has_its_empty_text(lang: str) -> None:
    for name, (html, text) in pages(lang).items():
        assert text and (text in html or json.dumps(text)[1:-1] in html), name  # markup or JS const


def test_empty_texts_exist_in_both_languages_and_differ() -> None:
    for k in (
        "excl_none",
        "rules_none",
        "seen_off_none",
        "onb5_none",
        "chain_none",
        "load_err",
        "onb6_cta",
    ):
        assert TEXT["ru"][k] != TEXT["en"][k], k


@pytest.mark.parametrize("lang", LANGS)
def test_chain_of_zero_steps_does_not_say_one_agent_handled_it(lang: str) -> None:
    html = chain_page(lang, {"steps": []})
    assert "один агент" not in html and "One agent" not in html
    assert "<ol" in html and "<li>" not in html and TEXT[lang]["chain_none"] in html


@pytest.mark.parametrize("lang", LANGS)
def test_no_blank_link_goes_nowhere(lang: str) -> None:
    htmls = [h for h, _ in pages(lang).values()]
    htmls += [share_page(lang, {**detail(), "persona": None}), main_page(lang, True, False)]
    htmls += [onboarding_page(lang, n) for n in range(1, 7)]
    for html in htmls:
        for tag in re.findall(r"<a [^>]*>", html):
            assert not ('href="#"' in tag and "_blank" in tag), tag


@pytest.mark.parametrize("lang", LANGS)
def test_share_send_button_is_hidden_until_the_link_exists(lang: str) -> None:
    html = share_page(lang, {**detail(), "persona": None})
    tag = re.search(r'<a id="send"[^>]*>', html)
    assert tag and "hidden" in tag.group(0) and "href" not in tag.group(0)
    assert '$("send").hidden = false' in html  # shown only in the success branch
    assert html.index('$("send").hidden = false') < html.index("catch {")


@pytest.mark.parametrize("lang", LANGS)
def test_soon_only_for_404_on_onb2_and_seen(lang: str) -> None:
    for html in (onboarding_page(lang, 2), seen_page(lang)):
        assert "404" in html and json.dumps(TEXT[lang]["load_err"]) in html


@pytest.mark.parametrize("lang", LANGS)
def test_onb6_has_one_button_and_says_everyone_has_pro_in_the_beta(lang: str) -> None:
    html = onboarding_page(lang, 6)
    assert TEXT[lang]["onb6_beta"] in html and "data-plan" not in html
    assert html.count('class="o-btn"') == 1 and 'class="o-ghost"' not in html
