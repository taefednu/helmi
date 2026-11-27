# Cyrillic phrases of the user
"""F30 phone REST (``/m/api/agents/factory/*``): start -> answers -> «understood» -> trial run ->
character -> create, on a scripted model and the in-memory Telegram."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi import FastAPI

from nod.adapters.tg_client import Dialog, RecentMessage
from nod.agent.spec import AgentSpec
from nod.agent_ctl import AgentCtl
from nod.agents import AgentBook
from nod.chat_policy import ChatInfo
from nod.chat_rules import ChatRules
from nod.db import OWNER_ID, UserDb, open_db
from nod.factory_api import build_factory_router
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_factory_v2 import ALL, builder, q, raw_json

NOW = datetime(2026, 11, 27, 9, tzinfo=UTC)


async def world(ai: bool = True) -> tuple[httpx.AsyncClient, Any]:
    conn = await open_db(":memory:")
    db = UserDb(conn, OWNER_ID)
    s = Settings(_env_file=None, db_path=":memory:", ui_lang="ru")  # pyright: ignore[reportCallIssue]
    rules = ChatRules(db, s)
    await rules.seed()
    tg = FakeTg(True)
    tg.infos["1"] = ChatInfo("private", 1, 1, ())
    tg.all_dialogs.append(Dialog("1", "Alina", "private"))
    tg.history["1"] = [RecentMessage("A", "Сколько стоит?", False, 1)]
    book = AgentBook(db, "ru")
    pushed: list[int] = []

    async def create(spec: AgentSpec, via: str) -> Any:
        return await book.create(spec, via, NOW)  # type: ignore[arg-type]

    async def push() -> None:
        pushed.append(1)

    hub = SimpleNamespace(
        book=book, settings=s, rules=rules, push_agents=push, pushed=pushed, tg=tg,
        link=SimpleNamespace(client=tg, connected=True), now=lambda: NOW,
        ctl=AgentCtl(None),  # type: ignore[arg-type]  # the trial policy is the real one
    )  # fmt: skip
    hub.ctl.dialogs, hub.ctl.create = tg.list_dialogs, create  # type: ignore[method-assign]
    app = FastAPI()
    app.state.hub = hub
    app.include_router(build_factory_router(lambda r: r.app.state.hub), prefix="/m/api")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t"), hub


U = "/m/api/agents/factory/"


async def test_the_whole_factory_flow() -> None:
    c, hub = await world()
    body = raw_json(
        "complex",
        [
            *ALL[:1],
            q("where", scope={"kind": "all_private"}),
            q("when", when_to_call="цена выше 1000"),
        ],
        persona={"temper": "business", "role": "scout"},
    )
    hub.ctl.builder = builder(body, json.dumps({"hits": [0]}))
    r = await c.post(U + "start", json={"text": "агент для клиентов"})
    assert r.status_code == 200, r.text
    draft = r.json()
    assert [x["slot"] for x in draft["questions"]] == ["where", "when", "never"]
    assert draft["persona"]["avatar"] == {
        "kind": "hero",
        "key": "scout",
        "seed": draft["persona"]["avatar"]["seed"],
    }
    # «enough» after the first answer: the page sends the answers it has
    fin = (await c.post(U + "finish", json={"draft": draft, "answers": [0]})).json()
    assert fin["spec"]["scope"]["kind"] == "all_private"
    assert "scope" not in fin["assumed"] and "when_to_call" in fin["assumed"]
    # the trial run is mandatory before the create button: «yesterday it would have acted N times»
    res = (await c.post(U + "trial", json={"spec": fin["spec"]})).json()
    assert res["count"] == 1 and res["examples"] == [{"chat": "Alina", "text": "Сколько стоит?"}]
    assert hub.tg.sent == []  # INV-1
    # «another»: the next free hero
    other = (await c.post(U + "persona", json={"persona": draft["persona"]})).json()
    assert other["avatar"]["key"] == "secretary" and other["name_ru"] == draft["persona"]["name_ru"]
    other["temper"] = "grumpy"
    made = await c.post(U + "create", json={"spec": fin["spec"], "persona": other})
    assert made.status_code == 201
    got = await hub.book.get(made.json()["id"])
    assert got.persona.avatar.key == "secretary" and got.persona.temper == "grumpy"
    assert hub.pushed  # the tile of the glasses is refreshed
    again = await c.post(U + "create", json={"spec": fin["spec"], "persona": other})
    assert again.status_code == 409  # the name is taken


async def test_without_a_model_the_factory_says_ai_off_and_telegram_off_stops_the_trial() -> None:
    c, hub = await world()
    assert (await c.post(U + "start", json={"text": "x"})).status_code == 503
    hub.ctl.builder = builder(raw_json())
    spec = AgentSpec.model_validate(json.loads(raw_json())["spec"]).model_dump()
    hub.link.connected = False
    assert (await c.post(U + "trial", json={"spec": spec})).status_code == 503


async def test_a_bad_model_answer_is_502_and_a_bad_icon_is_422() -> None:
    c, hub = await world()
    hub.ctl.builder = builder("not json")
    assert (await c.post(U + "start", json={"text": "x"})).status_code == 502
    spec = json.loads(raw_json())["spec"] | {"icon_key": "inbox"}
    persona = {"avatar": {"kind": "hero", "key": "owl"}, "temper": "business"}
    assert (await c.post(U + "create", json={"spec": spec, "persona": persona})).status_code == 422


async def test_request_stays_stateless_on_a_forged_answer_index() -> None:
    c, hub = await world()
    hub.ctl.builder = builder(raw_json("complex", ALL))
    draft = (await c.post(U + "start", json={"text": "x"})).json()
    fin = await c.post(U + "finish", json={"draft": draft, "answers": [99, None, -3]})
    assert fin.status_code == 200 and fin.json()["spec"] == draft["spec"]


def test_the_new_agent_page_has_the_factory_steps_in_both_languages() -> None:
    from nod.phone_agents import new_agent_page
    from nod.phone_text import TEXT

    for lang in ("en", "ru"):
        html = new_agent_page(lang)
        x = TEXT[lang]
        for k in ("p2_enough", "p2_recap", "p2_trial_h", "p2_other", "temper_grumpy", "skip"):
            assert json.dumps(x[k]) in html, k  # each is a JS constant of the page
        for step in ("start", "finish", "trial", "persona", "create"):
            assert f'post("{step}"' in html, step
        assert "innerHTML" not in html  # chat text and examples go through textContent only
        assert html.index('post("trial"') < html.index('post("create"')  # trial before create


# tz: F30-4 (gatekeeper: the trial was enforced by the page only)
async def test_create_is_refused_until_the_spec_was_tried() -> None:
    c, hub = await world()
    hub.ctl.builder = builder(*[json.dumps({"hits": [0]})] * 2)
    spec = json.loads(raw_json())["spec"]
    persona = {"avatar": {"kind": "hero", "key": "owl"}, "temper": "business"}
    refused = await c.post(U + "create", json={"spec": spec, "persona": persona})
    assert refused.status_code == 409 and refused.json()["detail"] == "trial_required"
    assert (await c.post(U + "trial", json={"spec": spec | {"name": "Other"}})).status_code == 200
    again = await c.post(U + "create", json={"spec": spec, "persona": persona})
    assert again.status_code == 409 and again.json()["detail"] == "trial_required"  # another spec
    assert (await c.post(U + "trial", json={"spec": spec})).status_code == 200
    assert (await c.post(U + "create", json={"spec": spec, "persona": persona})).status_code == 201


async def test_a_builder_without_a_client_is_ai_off_on_start_and_trial() -> None:
    """Replay has a Builder with no model behind it: 503 ai_off, not a 500 from `None.messages`."""
    from nod.agent.spec import Builder

    c, hub = await world()
    hub.ctl.builder = Builder(None, "replay")  # type: ignore[arg-type]
    r = await c.post(U + "start", json={"text": "x"})
    assert (r.status_code, r.json()["detail"]) == (503, "ai_off")
    spec = AgentSpec.model_validate(json.loads(raw_json())["spec"]).model_dump()
    r = await c.post(U + "trial", json={"spec": spec})
    assert (r.status_code, r.json()["detail"]) == (503, "ai_off")


async def test_the_trial_counts_only_the_last_48_hours_and_no_message_is_no_run() -> None:
    """F30-4: an old message is not looked at; nothing fresh at all is ``empty``, not «0 times»,
    and a spec with no run cannot be created."""
    c, hub = await world()
    hub.ctl.builder = builder(*[json.dumps({"hits": [0, 1]})] * 2)
    hub.tg.history["1"] = [
        RecentMessage("A", "old", False, 1, NOW - timedelta(hours=49)),
        RecentMessage("A", "fresh", False, 2, NOW - timedelta(hours=47)),
    ]
    spec = json.loads(raw_json())["spec"]
    res = (await c.post(U + "trial", json={"spec": spec})).json()
    assert res["scanned"] == 1 and res["examples"] == [{"chat": "Alina", "text": "fresh"}]
    hub.tg.history["1"] = [RecentMessage("A", "old", False, 1, NOW - timedelta(hours=49))]
    other = spec | {"name": "Other"}
    r = await c.post(U + "trial", json={"spec": other})
    assert (r.status_code, r.json()["detail"]) == (409, "empty")
    persona = {"avatar": {"kind": "hero", "key": "owl"}, "temper": "business"}
    made = await c.post(U + "create", json={"spec": other, "persona": persona})
    assert made.json()["detail"] == "trial_required"  # empty is not a run
