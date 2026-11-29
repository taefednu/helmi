# ruff: noqa: RUF001  # Cyrillic is the point of the language checks
"""Phone pages P1 (agent rows), P2 (new agent chat), P3 (agent inside). The REST layer they read
(/m/api/agents…) is stubbed on the app: the pages render from that public contract."""

import json
import re
from collections.abc import Generator
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from nod.phone_text import TEXT
from tests.test_phone import issue, make

XSS = "<script>alert(1)</script>"


def tile(id_: str, name: str, **kw: Any) -> dict[str, Any]:
    return {"id": id_, "name": name, "icon_key": "clients", "line": "2 waiting", "needs_you": 2,
            "display_mode": "cards", **kw}  # fmt: skip


def detail(id_: str = "clients", **kw: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": id_, "name": "Clients", "icon_key": "clients", "kind": "custom",
        "created_via": "voice", "created_at": "2026-11-26T09:00:00+00:00",
        "enabled": True, "paused": False,
        "spec": {
            "name": "Clients", "icon_key": "clients", "triggers": ["message"],
            "scope": {"kind": "chats", "chat_ids": [], "chat_names": ["Sam", "Omar"], "topic": ""},
            "instruction": "Answer prices briefly.", "rules": ["no discounts", "say hi"],
            "allowed_actions": ["reply"], "when_to_call": "when asked for a discount",
            "display_mode": "compact", "access": ["style", "projects"],
        },
        "history": [
            {"id": "h2", "at": "2026-11-25T18:30:00+00:00", "source": "glasses",
             "summary": "Be dry, no apologies", "before": {"instruction": "", "rules": []},
             "after": {"instruction": "x", "rules": []}},
            {"id": "h1", "at": "2026-11-25T10:00:00+00:00", "source": "phone",
             "summary": "Added a rule", "before": {"instruction": "", "rules": []},
             "after": {"instruction": "x", "rules": []}},
        ],
    }  # fmt: skip
    d |= kw
    return d


def stub_agents(c: TestClient, agents: list[dict[str, Any]] | None = None) -> None:
    """Stands in for GET /m/api/agents and /m/api/agents/{id} (the backend branch owns them)."""
    base = [detail("inbox", name="Inbox", kind="base", created_via="seed"), detail()]
    by_id = {a["id"]: a for a in (agents if agents is not None else base)}

    async def tiles() -> list[dict[str, Any]]:
        return [
            tile(a["id"], a["name"], paused=True if a["paused"] else None) for a in by_id.values()
        ]

    async def one(agent_id: str) -> dict[str, Any]:
        if agent_id not in by_id:
            raise HTTPException(404, "no_such_agent")
        return deepcopy(by_id[agent_id])

    routes = [APIRoute("/m/api/agents", tiles), APIRoute("/m/api/agents/{agent_id}", one)]
    c.app.router.routes[0:0] = routes  # type: ignore[attr-defined]  # before the real ones


@contextmanager
def phone(
    tmp_path: Path, lang: str = "en", agents: list[dict[str, Any]] | None = None
) -> Generator[TestClient]:
    with make(tmp_path, ui_lang=lang) as c:  # one start: a second one would build a new hub
        stub_agents(c, agents)
        c.get(f"/m?k={issue(c)}")
        c.app.state.tg_link.state = "connected"  # type: ignore[attr-defined]
        yield c


def test_agent_pages_need_the_session(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert c.get("/m/agents/new").status_code == 401
        assert c.get("/m/agents/clients").status_code == 401


# tz: F21-1
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_agent_pages_render_in_both_languages(tmp_path: Path, lang: str) -> None:
    assert TEXT["en"].keys() == TEXT["ru"].keys()
    with phone(tmp_path, lang) as c:
        pages = {
            p: c.get(p).text
            for p in ("/m", "/m/agents/new", "/m/agents/inbox", "/m/agents/clients")
        }
        pages["new"] = c.get("/m/agents/clients?new=1").text
    for name, html in pages.items():
        assert html.startswith("<!doctype html>") and f'lang="{lang}"' in html, name
        assert "KeyError" not in html and "{n}" not in html, name
        cyr = re.search("[а-яА-ЯёЁ]", html.replace("Русский", ""))  # the switch: own tongue
        assert (cyr is not None) == (lang == "ru"), name
    assert TEXT[lang]["toast_new"] in pages["new"] and TEXT[lang]["toast_new"] not in pages["/m"]


# tz: F11-3
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_new_agent_page_has_the_four_anketa_labels_and_the_draft_call(
    tmp_path: Path, lang: str
) -> None:
    x = TEXT[lang]
    with phone(tmp_path, lang) as c:
        html = c.get("/m/agents/new").text
    for k in ("an_where", "an_does", "an_calls", "an_never", "assumed", "edit"):
        assert x[k] in html, k
    assert x["p2_ask"] in html and json.dumps(x["skip"]) in html  # skip: a JS constant
    assert "/m/api/agents/factory/" in html and '"create"' in html  # F30: start ... create
    assert json.dumps(x["err_taken"]) in html  # a taken name has its phrase
    assert "innerHTML" not in html  # model text goes through textContent only


def test_main_page_rows_link_to_the_agent_and_each_has_its_own_pause(tmp_path: Path) -> None:
    x = TEXT["en"]
    paused = detail(name="Clients", paused=True)
    with phone(tmp_path, agents=[detail("inbox", name="Inbox", kind="base"), paused]) as c:
        html = c.get("/m").text
    assert html.count('class="pause"') == 2
    assert 'href="/m/agents/inbox"' in html and 'href="/m/agents/clients"' in html
    assert 'href="/m/agents/new"' in html and "grey row" not in html.split(x["new_agent"])[0][-80:]
    assert x["paused"] in html and 'data-id="clients" aria-label' in html
    assert re.search(r'data-id="inbox"[^>]*checked', html)  # on = working
    assert not re.search(r'data-id="clients"[^>]*checked', html)  # paused agent is off


def test_errands_has_no_pause_switch_and_says_why(tmp_path: Path) -> None:
    x = TEXT["en"]  # the API answers 409 pause_unsupported: a switch would silently flip back
    errands = detail("errands", name="Errands", kind="base")
    with phone(tmp_path, agents=[detail("inbox", name="Inbox", kind="base"), errands]) as c:
        main, one = c.get("/m").text, c.get("/m/agents/errands").text
    assert main.count('class="pause"') == 1 and 'data-id="errands"' not in main
    assert x["no_pause"] in one and 'id="pz"' not in one
    assert x["no_pause"] not in main and f'<span class="chip">{x["always_on"]}</span>' in main


def test_main_page_with_no_agents_still_renders(tmp_path: Path) -> None:
    with phone(tmp_path, agents=[]) as c:
        html = c.get("/m").text
    assert TEXT["en"]["agents_none"] in html and 'href="/m/agents/new"' in html


# tz: F12-2, F12-3
def test_agent_page_shows_history_with_rollback_and_the_editable_parts(tmp_path: Path) -> None:
    x = TEXT["en"]
    with phone(tmp_path) as c:
        html = c.get("/m/agents/clients").text
    assert html.count('data-back="') == 2 and 'data-back="h2"' in html
    assert "Be dry, no apologies" in html and x["src_glasses"] in html and x["src_phone"] in html
    assert x["rollback"] in html and '<time datetime="2026-11-25T18:30:00+00:00"></time>' in html
    assert "2026-11-25 18:30" not in html  # no raw UTC on the page: JS shows local time
    assert "working · created by voice" in html
    assert "Answer prices briefly." in html and x["change"] in html
    assert html.count("data-rule=") == 2 and html.count("data-del=") == 2
    assert re.search(r'data-mode="compact" aria-pressed="true"', html)  # current display mode
    assert re.search(r'data-mode="cards" aria-pressed="false"', html)
    assert x["pv_compact"] in html and x["pv_cards"].split("\n")[0] not in html
    assert re.search(r'data-sec="style" checked', html) and re.search(r'data-sec="people">', html)
    assert "Sam, Omar" in html and x["trg_message"] in html  # where / when, read-only
    assert 'id="del"' in html and x["delete"] in html  # custom agent can be deleted


def test_base_agent_has_no_delete_and_inbox_never_reads_about(tmp_path: Path) -> None:
    base = detail("inbox", name="Inbox", kind="base", created_via="seed", history=[])
    base["spec"]["access"] = ["about", "style"]
    with phone(tmp_path, agents=[base]) as c:
        html = c.get("/m/agents/inbox").text
    x = TEXT["en"]
    assert 'id="del"' not in html and x["delete"] not in html and 'id="delyes"' not in html
    assert re.search(r'data-sec="about" disabled>', html)  # privacy: always closed
    assert x["hist_none"] in html and x["ag_active"] in html and "base agent" in html


def test_unknown_agent_is_404(tmp_path: Path) -> None:
    with phone(tmp_path) as c:
        r = c.get("/m/agents/nope")
    assert r.status_code == 404 and TEXT["en"]["not_found"] in r.text


# tz: F12-3 (names, instructions and history phrases come from a model or the user)
def test_everything_from_data_is_escaped(tmp_path: Path) -> None:
    evil = detail(name=XSS, kind="custom")
    evil["spec"]["instruction"] = XSS + "</textarea>"
    evil["spec"]["rules"] = [XSS]
    evil["spec"]["scope"] = {"kind": "topic", "chat_ids": [], "chat_names": [], "topic": XSS}
    evil["history"][0]["summary"] = XSS
    evil["history"][0]["id"] = '"><img src=x onerror=1>'
    with phone(tmp_path, agents=[evil, detail("inbox", name="Inbox")]) as c:
        page = c.get("/m/agents/clients").text
        main = c.get("/m").text
    for html in (page, main):
        assert "<script>alert" not in html and "<img src=x" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "</textarea></textarea>" not in page and page.count("<script>") == 1  # only ours


# tz: F21-1
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_agent_page_lists_recent_errands_or_says_there_are_none(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    items = [
        {"title": "Quote <b>", "state": "needs_you", "updated_at": "2026-11-26T10:05:00+00:00"},
        {"title": "Invoice", "state": "done", "updated_at": "2026-11-25T08:00:00+00:00"},
    ]
    with phone(tmp_path, lang, agents=[detail(recent_items=items)]) as c:
        full = c.get("/m/agents/clients").text
    with phone(tmp_path, lang, agents=[detail(recent_items=[])]) as c:
        empty = c.get("/m/agents/clients").text
    assert x["h_items"] in full and x["h_items"] in empty
    assert "Quote &lt;b&gt;" in full and "Invoice" in full  # escaped
    assert x["st_needs_you"] in full and x["st_done"] in full
    assert '<time datetime="2026-11-26T10:05:00+00:00"></time>' in full
    assert x["items_none"] in empty and x["items_none"] not in full


def test_display_segments_cannot_overflow_the_card(tmp_path: Path) -> None:
    with phone(tmp_path) as c:
        html = c.get("/m/agents/clients").text
    assert ".segs .seg{flex:1;min-width:0" in html
    assert "input[type=checkbox]:not(:checked){appearance:none" in html  # off = dark, on = green


# tz: F31-5
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_home_and_agent_show_the_character_and_working_buttons(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    persona = {"avatar": {"kind": "hero", "key": "owl"}, "temper": "business"}
    agents = [detail("inbox", name="Inbox", kind="base"), detail(persona=persona)]
    with phone(tmp_path, lang, agents=agents) as c:
        home, one, inbox = (
            c.get("/m").text,
            c.get("/m/agents/clients").text,
            c.get("/m/agents/inbox").text,
        )
        pngs = [c.get(f"/m/characters/{k}.png").status_code for k in ("postman", "owl")]
    assert "/m/characters/postman.png" in home and "/m/characters/seller.png" in home
    assert 'href="/m/seen"' in home and 'href="/m/agents/new"' in home and x["home_today"] in home
    assert "/m/characters/owl.png" in one  # the stored hero wins over the icon map
    assert 'href="/m/share/clients"' in one and 'href="/m"' in one and 'id="other"' in one
    assert 'id="other"' not in inbox and "/m/characters/postman.png" in inbox
    assert pngs == [200, 200]  # the pictures the pages point at exist


# an old agent saved with a schedule (no scheduler exists): the page says «soon», not a promise
def test_agent_page_marks_schedule_and_command_soon_but_not_the_errands_command(
    tmp_path: Path,
) -> None:
    x = TEXT["en"]
    old = detail("old")
    old["spec"]["triggers"] = ["message", "schedule", "command"]
    errands = detail("errands", name="Errands", kind="base")
    errands["spec"]["triggers"] = ["command"]
    with phone(tmp_path, agents=[old, errands]) as c:
        page, base = c.get("/m/agents/old").text, c.get("/m/agents/errands").text
    assert f"{x['trg_schedule']} ({x['soon']})" in page
    assert f"{x['trg_command']} ({x['soon']})" in page
    assert f"{x['trg_message']} ·" in page  # message stays plain
    assert x["trg_command"] in base and f"{x['trg_command']} ({x['soon']})" not in base


# the redesign: folded sections with counts, a labelled example, a fold for a long instruction
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_agent_page_folds_sections_with_counts_and_labels_the_example(
    tmp_path: Path, lang: str
) -> None:
    x = TEXT[lang]
    long = detail(recent_items=[])
    long["spec"]["instruction"] = "Be brief. " * 30
    with phone(tmp_path, lang, agents=[long]) as c:
        html = c.get("/m/agents/clients").text
    for fid, label, n in (("g1", x["h_rules"], 2), ("g2", x["h_hist"], 2), ("g3", x["h_items"], 0)):
        head = f'<details class="ag-f" id="{fid}"><summary><span>{label}</span>'
        assert head + f'<span class="dim">{n}<i' in html
    assert '<details class="ag-f" id="g1" open' not in html  # folded by default
    assert x["pv_note"] in html and 'id="imore"' in html and "ag-clamp" in html
    assert '<i class="hm-dot"></i>' in html and 'width="128"' in html


def test_new_agent_page_carries_the_soon_note(tmp_path: Path) -> None:
    with phone(tmp_path) as c:
        html = c.get("/m/agents/new").text
    assert "draft.soon" in html and TEXT["en"]["p2_soon"] in html


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_character_card_shows_the_hero_name_in_the_page_language_not_the_key(
    tmp_path: Path, lang: str
) -> None:
    with phone(tmp_path, lang) as c:
        html = c.get("/m/agents/new").text
    assert f'"seller": {json.dumps(TEXT[lang]["hero_seller"])}' in html  # the name map is sent
    assert "Object.values(a.parts" not in html  # the raw role key is no longer printed


# the factory is a wizard: one question on a screen, no input under a ready draft, Create only
# after a trial that ran
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_new_agent_page_is_a_step_by_step_wizard(tmp_path: Path, lang: str) -> None:
    x = TEXT[lang]
    with phone(tmp_path, lang) as c:
        html = c.get("/m/agents/new").text
    assert 'id="stage"' in html and "wz-bar" in html and "wz-opt" in html  # one screen at a time
    assert '$("s0").hidden = true' in html  # the input form goes away after /start
    assert "const SKIP" in html and json.dumps(x["p2_q_n"]) in html  # progress «Question i of n»
    assert "trialOk" in html and json.dumps(x["p2_trial_again"]) in html  # no trial, no Create
    assert '"empty": ' + json.dumps(x["p2_trial_empty"]) in html  # an empty trial says what to do
    assert 'id="chat"' not in html  # the old ribbon of bubbles is gone


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_wizard_result_shows_full_texts_in_one_card_with_a_neutral_default_mark(
    tmp_path: Path, lang: str
) -> None:
    """Critic 29.11 #10: «Does» is the whole instruction (the 46-character line is the glasses'),
    the default mark is grey, «Calls you when» takes the bare condition, one card holds the rows."""
    x = TEXT[lang]
    with phone(tmp_path, lang) as c:
        html = c.get("/m/agents/new").text
    assert 'if (k === "does") return spec.instruction || understood;' in html
    assert 'if (k === "calls") return spec.when_to_call || understood;' in html
    assert '<small class="tag" hidden>' + x["assumed"] in html and "tag ok" not in html
    assert html.count('class="wz-row') == 5 and 'class="wz-card wz-rows"' in html
    assert x["an_calls"].endswith(("when", "когда")) and "Зову" not in x["an_calls"]


def test_the_switch_means_the_same_on_the_home_and_on_the_agent_page(tmp_path: Path) -> None:
    """Critic 29.11 #5: on = the agent works, on both pages; only the PATCH body is inverted."""
    x = TEXT["en"]
    working, paused = detail("clients", name="Clients"), detail("sam", name="Sam", paused=True)
    with phone(tmp_path, agents=[working, paused]) as c:
        home = c.get("/m").text
        pages = {a: c.get(f"/m/agents/{a}").text for a in ("clients", "sam")}
    for a, on in (("clients", True), ("sam", False)):
        assert bool(re.search(rf'data-id="{a}"[^>]*checked', home)) is on
        assert bool(re.search(r'id="pz" checked', pages[a])) is on
        assert x["ag_active"] in pages[a]
    assert 'paused: !$("pz").checked' in pages["clients"]  # the API still takes «paused»


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_zone_question_offers_the_folders_and_the_primary_button_is_docked(
    tmp_path: Path, lang: str
) -> None:
    """Live run 29.11: the «where» question lists the user's folders like the «Where» picker
    (same scope payload, label «Folder “x”»); Create / skip sit in a dock above the tab bar."""
    x = TEXT[lang]
    with phone(tmp_path, lang) as c:
        html = c.get("/m/agents/new").text
    assert 'if (q.slot === "where") for (const f of FOLDERS)' in html
    assert "fmt(SC.folder_is, {title: f.title})" in html
    assert json.dumps(x["scope_folder_is"]) in html
    assert 'kind: "folder", chat_ids: [], chat_names: [], topic: "", folder_id: folder.id' in html
    assert "dock.append(main, errLine)" in html and ".wz-dock{position:sticky;bottom:calc(" in html
