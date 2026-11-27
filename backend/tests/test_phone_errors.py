"""Phone errors (T04): the words come from the `detail` code of the answer, not from the status.
The pages are plain HTML + JS, so this checks what the script is given and what it branches on."""

import json
import re
from pathlib import Path

import pytest

from nod.phone_pages_c import _T, import_page  # pyright: ignore[reportPrivateUsage]
from nod.phone_text import TEXT
from tests.test_phone_agents import phone

RECIPE = {"name": "R", "icon_key": "clients", "instruction": "x", "persona": None}
# detail code -> table key, for the codes the API really sends (factory_api.py, phone_api.py)
NEW = {"ai_off": "err_ai_off", "ai_error": "err_ai", "net": "err_net",
       "telegram_off": "err_telegram_off", "trial_required": "err_trial_required",
       "name is taken": "err_taken", "gen": "err_gen"}  # fmt: skip
IMP = {"name is taken": "imp_taken", "trial_required": "imp_need_trial", "ai_off": "imp_ai_off",
       "telegram_off": "imp_tg_off", "net": "imp_net"}  # fmt: skip


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_new_agent_page_maps_each_code_to_its_own_text(tmp_path: Path, lang: str) -> None:
    with phone(tmp_path, lang) as c:
        html = c.get("/m/agents/new").text
    assert not re.search(r"status === (409|422|502|503)", html)  # no branch on an error status
    for code, key in NEW.items():
        assert json.dumps(code) + ": " + json.dumps(TEXT[lang][key]) in html, code
    assert json.dumps(TEXT[lang]["p2_trial_again"]) in html  # the trial button
    assert 'detail === "trial_required"' in html
    assert ".catch(" in html  # a dead network is an answer, not an exception: "thinking" goes away


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_import_page_maps_each_code_to_its_own_text(lang: str) -> None:
    html = import_page(lang, "abc", RECIPE, True)
    assert not re.search(r"status === (409|422|502|503)", html)
    for key in (*IMP.values(), "imp_run_trial"):
        assert json.dumps(_T[lang][key]) in html, key
    for code, key in IMP.items():
        if code != "net":
            assert f"{code}: X.{key}" in html or f'"{code}": X.{key}' in html, code
    assert '=== "trial_required"' in html and ".catch(() => null)" in html


def test_tables_have_the_same_error_keys_in_both_languages() -> None:
    for key in NEW.values():
        assert TEXT["en"][key] and TEXT["ru"][key], key
    for key in (*IMP.values(), "imp_run_trial"):
        assert _T["en"][key] and _T["ru"][key], key
