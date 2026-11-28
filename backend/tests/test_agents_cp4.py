# ruff: noqa: RUF001  # Cyrillic phrases of the user
"""CP4 backend: agents by words (F11, F12). A fake model, no network, no sleeping."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import aiosqlite
import pytest
from fastapi import FastAPI, Request

from nod.agent.claude import ClaudeRuntime
from nod.agent.errands import ErrandInput, ErrandsAgent
from nod.agent.inbox import InboxAgent
from nod.agent.runtime import AgentError
from nod.agent.spec import (
    DRAFT_SYSTEM,
    QUESTIONS_MAX,
    AgentDraft,
    AgentSpec,
    Builder,
    apply_answers,
)
from nod.agent.triage import TriageResult, triage
from nod.agents import AgentBook, AgentBrief
from nod.db import OWNER_ID, UserDb, open_db
from nod.gateway import Hub
from nod.phone import require_phone
from nod.schemas import Item, utf16_len
from nod.settings import Settings
from tests.test_agent_support import NOW, FakeClient, FakeReader, reply, series, text, use
from tests.test_live import FakeStt, frames_until, msg
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export


async def _as_owner(request: Request) -> None:
    """Stands in for the phone session: the request belongs to the owner's hub (F25)."""
    request.state.hub = request.app.state.hub


PHRASES = [
    "Агент для клиентов: цены и сроки, жалобы сразу мне",
    "Pitcher that helps me pitch my startup, long texts to read aloud",
    "Digest of the Work group every evening",
    "Agent for the rent chat, only reminders about payments",
    "Отвечай родителям коротко и тепло",
]


def spec_json(name: str = "Клиенты", **over: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "name": name,
        "icon_key": "clients",
        "scope": {"kind": "topic", "chat_ids": [], "chat_names": [], "topic": "цены и сроки"},
        "triggers": ["message"],
        "instruction": "Отвечай клиентам про цены и сроки. Жалобы не обсуждай.",
        "rules": ["без извинений"],
        "allowed_actions": ["reply"],
        "when_to_call": "Жалобы и спорное",
        "display_mode": "cards",
        "access": [],
    }
    return spec | over


def draft_json(
    name: str = "Клиенты", questions: int = 0, spec: dict[str, Any] | None = None
) -> str:
    q = {
        "text": "Где следить?",
        "options": [
            {"label": "Все личные", "scope": {"kind": "all_private"}},
            {"label": "Только Работа", "display_mode": "compact"},
        ],
    }
    return json.dumps(
        {
            "spec": spec or spec_json(name),
            "understood": {"does": "Отвечаю про цены"},
            "assumed": ["scope"],
            "questions": [q] * questions,
        }
    )


def factory_json(name: str = "Клиенты", questions: int = 0) -> str:
    """The factory's answer (F30): ``questions`` of five slots, a hero for a seller."""
    slots = ["where", "allowed", "when", "never", "other"]
    qs = [
        {"slot": slots[i], "text": f"Вопрос {i}?",
         "options": [{"label": "Да", "display_mode": "compact"}, {"label": "Нет"}]}
        for i in range(questions)
    ]  # fmt: skip
    return json.dumps(
        {
            "spec": spec_json(name),
            "understood": {"does": "Отвечаю про цены"},
            "assumed": ["scope", "allowed_actions", "when_to_call", "rules"],
            "complexity": "complex" if questions > 1 else "simple",
            "questions": qs,
            "persona": {"temper": "friendly", "role": "seller"},
        }
    )


def builder(*bodies: str) -> tuple[Builder, FakeClient]:
    client = FakeClient(*[reply(text(b), stop="end_turn") for b in bodies])
    return Builder(client, "sonnet"), client  # type: ignore[arg-type]


# ── F11-1, F11-4: a phrase becomes a valid spec ──────────────────────────────────────────────
# tz: F11-1
@pytest.mark.parametrize("phrase", PHRASES)
async def test_five_phrases_give_a_valid_spec(phrase: str) -> None:
    b, client = builder(draft_json("Агент"))
    d = await b.draft(phrase)
    AgentDraft.model_validate(d.model_dump())  # the schema holds
    assert len(d.spec.name) <= 20 and d.spec.triggers and d.spec.instruction
    assert d.assumed == ["scope"] and d.spec.access == []
    call = client.messages.calls[0]
    assert call["model"] == "sonnet" and phrase in call["messages"][0]["content"]
    assert phrase not in str(call["system"])  # the phrase is data, not part of the prompt


# tz: F11-1
async def test_a_name_over_the_budget_or_an_empty_instruction_is_rejected() -> None:
    d = await builder(draft_json("Очень длинное имя агента для плитки"))[0].draft("x")
    assert len(d.spec.name) <= 20 and d.spec.name.endswith("…")  # fitted, not rejected
    empty = spec_json(instruction="  ")
    with pytest.raises(AgentError):
        await builder(draft_json(spec=empty))[0].draft("x")


# tz: F11-1
async def test_an_icon_outside_the_set_falls_back_to_generic_and_unknown_actions_fail() -> None:
    d = await builder(draft_json(spec=spec_json(icon_key="inbox")))[0].draft("x")
    assert d.spec.icon_key == "generic"
    with pytest.raises(AgentError):  # only propose_* kinds that exist
        await builder(draft_json(spec=spec_json(allowed_actions=["send"])))[0].draft("x")


# tz: F11-1
async def test_every_limited_field_of_a_draft_is_fitted_never_rejected() -> None:
    """Review CP4 #9 and the gate: a model that overshoots any limit still gives a draft."""
    long = "Слежу за всеми личными чатами и отвечаю на вопросы клиентов про цены и сроки 😀😀😀"
    q = {
        "text": long,
        "options": [
            {"label": "Только выбранные чаты", "scope": {"kind": "topic", "topic": long}},
            {"label": long, "when_to_call": long * 3},
            {"label": "Третий вариант", "display_mode": "compact"},
            {"label": "Четвёртый лишний"},
        ],
    }
    body = {
        "spec": spec_json(
            name="Очень длинное имя агента для плитки",
            scope={"kind": "topic", "chat_ids": [], "chat_names": [], "topic": long},
            when_to_call=long * 3, rules=[long * 2] * 11,
        ),
        "understood": {"does": long},
        "assumed": [],
        "questions": [q],
    }  # fmt: skip
    d = await builder(json.dumps(body))[0].draft("x")
    out = d.model_dump()
    AgentDraft.model_validate(out)  # every budget holds, in UTF-16 units
    assert utf16_len(d.spec.name) <= 20 and utf16_len(d.understood.does) <= 46
    assert utf16_len(d.spec.scope.topic) <= 60 and len(d.spec.when_to_call) <= 120
    assert len(d.spec.rules) == 10 and all(len(r) <= 120 for r in d.spec.rules)
    qq = d.questions[0]
    assert utf16_len(qq.text) <= 60 and len(qq.options) == 3
    assert all(utf16_len(o.label) <= 20 for o in qq.options)
    assert utf16_len(d.understood.where) <= 46 and utf16_len(d.understood.calls) <= 92
    assert "at most 46 characters" in DRAFT_SYSTEM  # the model is asked first


class _StubIngest:
    def __init__(self) -> None:
        self.commands: list[str] = []

    async def command(self, text: str) -> None:
        self.commands.append(text)


class _StubHub:
    def __init__(self) -> None:
        self.ingest = _StubIngest()
        self.published: list[str] = []
        self.ctl: Any = None
        self.settings = SimpleNamespace(ui_lang="ru")
        self.link = SimpleNamespace(client=None, connected=False)  # no Telegram: no trial

        async def taken() -> tuple[set[str], list[Any]]:
            return set(), []

        self.book = SimpleNamespace(taken=taken)

    async def publish(self, type_: str, payload: dict[str, Any]) -> None:
        self.published.append(type_)


# tz: F18 (review CP4 #2, decision 26.11)
@pytest.mark.parametrize(
    ("kind", "draft_made"), [("agent", True), ("errand", False), ("command", False)]
)
async def test_a_hold_on_home_is_told_apart_by_meaning(kind: str, draft_made: bool) -> None:
    from nod.agent.triage import VoiceRoute
    from nod.agent_ctl import AgentCtl

    hub = _StubHub()
    ctl = AgentCtl(cast("Hub", hub))
    hub.ctl = ctl
    ctl.builder = builder(factory_json())[0]

    async def route(text: str) -> VoiceRoute:
        return VoiceRoute(kind=kind, counterpart="Alina", goal="g")  # type: ignore[arg-type]

    ctl.route = route
    await ctl.on_command("фраза", "home")
    assert (hub.published == ["agent.draft"]) is draft_made
    assert hub.ingest.commands == ([] if draft_made else ["фраза"])  # the ordinary path


# tz: F18
async def test_a_hold_on_home_that_cannot_be_told_is_a_draft() -> None:
    from nod.agent_ctl import AgentCtl

    hub = _StubHub()
    ctl = AgentCtl(cast("Hub", hub))
    hub.ctl = ctl
    ctl.builder = builder(factory_json())[0]

    async def broken(text: str) -> Any:
        raise AgentError("timeout")

    ctl.route = broken
    await ctl.on_command("фраза", "home")
    assert hub.published == ["agent.draft"] and hub.ingest.commands == []


# tz: F18: the prompt really names the three classes
async def test_the_route_prompt_has_the_agent_class() -> None:
    from nod.agent.triage import ROUTE_SYSTEM, route_voice

    client = FakeClient(
        reply(text('{"kind": "agent", "counterpart": "", "goal": ""}'), stop="end_turn")
    )
    got = await route_voice(client, "haiku", "сделай агента, который отвечает клиентам", 5)  # type: ignore[arg-type]
    assert got.kind == "agent"
    for words in ('kind is "agent"', '"errand"', '"command"', "сделай агента"):
        assert words in ROUTE_SYSTEM


# tz: F11-1 (UX audit: no cut mid-word, first person)
async def test_does_is_cut_at_a_word_and_the_prompt_asks_for_the_first_person() -> None:
    body = json.loads(draft_json())
    body["understood"] = {"does": "Отвечаю клиентам про цены и сроки, сначала показываю тебе"}
    does = (await builder(json.dumps(body))[0].draft("x")).understood.does
    assert does == "Отвечаю клиентам про цены и сроки, сначала…" and len(does) <= 46
    assert "FIRST person" in DRAFT_SYSTEM and "сначала показываю тебе" in DRAFT_SYSTEM


# tz: F11-1 (review CP4 #3)
async def test_a_group_binds_by_exact_title_a_private_chat_only_by_username(
    make_series: Callable[..., Series],
) -> None:
    from nod.adapters.tg_client import Dialog

    s = make_series()
    hub = _hub(s)
    found = [
        Dialog("11", "Мама", "private"), Dialog("12", "Alina Petrova", "private", ("alina_p",)),
        Dialog("-5", "Работа", "group"), Dialog("-6", "Работа", "group"),
        Dialog("-7", "Team", "group"), Dialog("-8", "Team news", "channel"),
    ]  # fmt: skip

    async def dialogs(q: str, n: int) -> list[Dialog]:
        return [d for d in found if q.lower() in d.title.lower()]

    hub.ctl.dialogs = dialogs
    chats = spec_json(
        scope={"kind": "chats", "chat_ids": [], "topic": "",
               "chat_names": ["мама", "@Alina_P", "Alina Petrova", "Работа", "Team", "Bob"]},
    )  # fmt: skip
    hub.ctl.builder = builder(*[draft_json(spec=chats)] * 2)[0]
    d = await hub.ctl.draft("x")
    assert d.spec.scope.chat_ids == ["12", "-7"]  # @username and a unique group title only
    sc = d.spec.scope  # match keys and display apart: bound chats leave the names (CP4 review)
    assert sc.chat_names == ["мама", "Alina Petrova", "Работа", "Bob"]
    assert sc.chat_labels == ["Alina Petrova (@alina_p)", "Team"]
    assert d.understood.where.startswith("No chat found: мама") and "scope" in d.assumed
    hub.ctl.dialogs = None  # Telegram off: nothing resolves, nothing is guessed
    d = await hub.ctl.draft("x")
    assert d.spec.scope.chat_ids == []


# tz: F11-5 (security review: a label is display, never a key)
async def test_a_bound_chat_matches_by_id_only_and_a_label_never_matches() -> None:
    db = await open_db(":memory:")
    book = AgentBook(UserDb(db, OWNER_ID), "en")
    scope = {
        "kind": "chats", "chat_ids": ["12", "-7"], "chat_names": ["Работа"],
        "chat_labels": ["Alina Petrova (@alina_p)", "Team"], "topic": "",
    }  # fmt: skip
    spec = AgentSpec.model_validate(spec_json("Свои", scope=scope))
    aid = (await book.create(spec, "phone", datetime(2026, 11, 26, tzinfo=UTC))).id

    async def ids(chat_id: str, title: str, private: bool) -> list[str]:
        return [b.id for b in await book.routable(chat_id, title, private)]

    assert await ids("12", "whatever", True) == [aid]  # a private chat: its id
    assert await ids("-7", "other", False) == [aid]  # a group: its id
    assert await ids("-9", "Alina Petrova (@alina_p)", False) == []  # a group titled as a label
    assert await ids("-9", "Team", False) == []  # a group with the title of a bound one
    assert await ids("13", "Alina Petrova (@alina_p)", True) == []  # nor a private chat
    assert await ids("-5", "работа", False) == [aid]  # an unresolved name still matches a group
    assert await ids("14", "Работа", True) == []  # but never a private chat
    await db.close()


# tz: F11-1
async def test_where_and_calls_come_from_the_spec_not_from_the_model() -> None:
    topic = (await builder(draft_json())[0].draft("x")).understood
    assert topic.where == "цены и сроки" and topic.calls == "Зову тебя: Жалобы и спорное"
    chats = spec_json(
        scope={"kind": "chats", "chat_ids": [], "chat_names": ["Alina", "Работа"], "topic": ""},
        when_to_call="",
    )
    u = (await builder(draft_json(spec=chats))[0].draft("x")).understood
    assert u.where == "Чаты: Alina, Работа" and u.calls == "Тебя не зову"
    allp = spec_json(scope={"kind": "all_private", "chat_ids": [], "chat_names": [], "topic": ""})
    assert (await builder(draft_json(spec=allp))[0].draft("x")).understood.where == (
        "Все личные чаты"
    )


# tz: F11-1
async def test_assumed_names_only_spec_fields_and_the_prompt_says_to_list_only_inventions() -> None:
    body = json.loads(draft_json())
    body["assumed"] = ["scope", "when_to_call"]
    d = await builder(json.dumps(body))[0].draft("x")
    assert set(d.assumed) <= set(AgentSpec.model_fields)
    body["assumed"] = ["not_a_field"]
    with pytest.raises(AgentError) as e:
        await builder(json.dumps(body))[0].draft("x")
    assert e.value.code == "bad_output"
    assert "the user stated in the phrase" in DRAFT_SYSTEM and "never listed" in DRAFT_SYSTEM


# tz: F11-4
async def test_more_than_two_questions_are_cut_to_two() -> None:
    d = await builder(draft_json(questions=4))[0].draft("x")
    assert len(d.questions) == QUESTIONS_MAX == 2


# tz: F11-4
async def test_skip_keeps_the_default_and_an_option_changes_the_spec() -> None:
    d = await builder(draft_json(questions=2))[0].draft("x")
    assert apply_answers(d, [(0, None), (1, None)]) == d.spec  # skip everything
    assert apply_answers(d, [(0, 0)]).scope.kind == "all_private"
    assert apply_answers(d, [(1, 1)]).display_mode == "compact"
    assert apply_answers(d, [(5, 0), (0, 9)]) == d.spec  # unknown indexes are skipped


# ── F12: the edit and the migration ──────────────────────────────────────────────────────────
# tz: F12-1
async def test_edit_output_over_the_toast_budget_is_rejected() -> None:
    ok = json.dumps({"new_instruction": "i", "new_rules": ["r"], "toast": "Писать сухо"})
    e = await builder(ok)[0].edit("old", [], "суше")
    assert e.toast == "Писать сухо" and e.new_rules == ["r"]
    bad = json.dumps({"new_instruction": "i", "new_rules": [], "toast": "x" * 47})
    with pytest.raises(AgentError):
        await builder(bad)[0].edit("old", [], "суше")


# tz: F11-2
async def test_an_old_database_gets_the_new_columns_and_errands_become_compact(
    tmp_path: Path,
) -> None:
    path = tmp_path / "old.db"
    async with aiosqlite.connect(path) as old:
        await old.execute(
            "CREATE TABLE agents (id TEXT PRIMARY KEY, name TEXT NOT NULL, icon_key TEXT NOT NULL,"
            " kind TEXT NOT NULL, instruction TEXT NOT NULL, rules TEXT NOT NULL,"
            " enabled INTEGER NOT NULL, paused INTEGER NOT NULL, display_mode TEXT NOT NULL,"
            " created_via TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        await old.execute(
            "INSERT INTO agents VALUES "
            "('errands','E','errands','base','','[]',1,0,'items','seed','t')"
        )
        await old.commit()
    db = await open_db(path)
    async with db.execute("SELECT * FROM agents") as cur:
        row = await cur.fetchone()
    assert row is not None
    assert row["display_mode"] == "compact"
    assert {"scope", "triggers", "allowed_actions", "when_to_call"} <= set(row.keys())
    await db.close()


# ── integration over the app ─────────────────────────────────────────────────────────────────
def _login(s: Series) -> None:
    s.client.app.dependency_overrides[require_phone] = _as_owner  # type: ignore[attr-defined]


def _hub(s: Series) -> Hub:
    return cast("FastAPI", s.client.app).state.hub


class Rec:
    """What the agent runtime was asked: system prompts and tool names of every run."""

    def __init__(self) -> None:
        self.systems: list[str] = []
        self.tool_names: list[list[str]] = []


def _use(
    s: Series,
    builder_: Builder,
    agent_for: Callable[[], str | None] = lambda: None,
    call_through: bool = True,
) -> Rec:
    """The fake model for the builder; triage routes to ``agent_for()`` (None: the inbox)."""
    _hub(s).ctl.builder = builder_
    rec, orig = Rec(), s.rt.run

    async def run(**kw: Any) -> Any:
        rec.systems.append(kw["system"])
        rec.tool_names.append([t.name for t in kw["tools"]])
        s.rt.users.append(kw["user"])
        return await orig(**kw) if call_through else None

    s.rt.run = run  # type: ignore[method-assign]

    async def triage_fn(inp: Any) -> TriageResult:
        s.triaged.append(inp)
        return TriageResult(
            needs_action=True, reason="r", kind="question", agent=agent_for() or "inbox"
        )

    s.ingest.triage_fn = triage_fn
    return rec


def _tried(s: Series, **over: Any) -> None:
    """The trial run of the spec is done (F30-4): the phone may hire it."""
    _hub(s).ctl.trialed.add(AgentSpec.model_validate(spec_json(**over)).model_dump_json())


def _create(s: Series, **over: Any) -> str:
    _tried(s, **over)
    r = s.client.post("/m/api/agents", json={"spec": spec_json(**over)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _ask(s: Series, body: str = "сколько стоит лендинг и когда сделаете?") -> None:
    s.deliver(msg(msg_id=1, text=body))
    s.clock.t = 30
    s.close()


# tz: F11-5
def test_a_new_agent_takes_a_fitting_message_and_nothing_is_sent(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, builder(draft_json())[0], lambda: aid)
    aid = _create(s)
    tile = next(t for t in s.client.get("/m/api/agents").json() if t["id"] == aid)
    assert tile["name"] == "Клиенты" and tile["icon_key"] == "clients"
    assert tile["display_mode"] == "cards" and tile["needs_you"] == 0
    with s.ws() as ws:
        hello = ws.receive_json()["payload"]
        assert aid in [a["id"] for a in hello["agents"]]  # a tile at once (F11-2, backend part)
        _ask(s)
        card = frames_until(ws, "card.new")[-1]["payload"]
    assert card["agent_id"] == aid and card["status"] == "pending"
    assert s.triaged[0].agents[0].id == aid  # triage saw the agent's short description
    assert "Отвечай клиентам про цены" in rec.systems[0]  # its instruction is the prompt
    assert "без извинений" in rec.systems[0]
    assert s.tg.sent == []  # INV-1: only the executor sends, and only an approved card
    tile = next(t for t in s.client.get("/m/api/agents").json() if t["id"] == aid)
    assert tile["needs_you"] == 1  # the card shows under the agent's tile
    inbox = next(t for t in s.client.get("/m/api/agents").json() if t["id"] == "inbox")
    assert inbox["needs_you"] == 0


# tz: F11-5
def test_tiles_are_pushed_when_a_card_of_a_custom_agent_comes_and_is_decided(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    _use(s, builder(draft_json())[0], lambda: aid)
    aid = _create(s)

    def needs(frames: list[dict[str, Any]]) -> int:
        tiles = frames[-1]["payload"]["agents"]
        return next(t["needs_you"] for t in tiles if t["id"] == aid)

    with s.ws() as ws:
        ws.receive_json()  # hello
        _ask(s)
        card = frames_until(ws, "card.new")[-1]["payload"]
        assert needs(frames_until(ws, "agents")) == 1  # the tile follows the card at once
        r = s.client.post(f"/api/cards/{card['id']}/skip?token={s.token}", json={"version": 1})
        assert r.status_code == 200
        assert needs(frames_until(ws, "agents")) == 0  # and the decision


# tz: F11-5
def test_a_card_and_the_item_linked_to_it_count_once_on_the_tile(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    _use(s, builder()[0], lambda: aid)
    aid = _create(s)
    _ask(s)
    (card,) = s.queue()
    hub = _hub(s)
    item = Item.model_validate(
        {
            "id": "it1", "agent_id": aid, "title": "Клиент", "line": "Ждёт ответа",
            "state": "needs_you", "was": "", "now": "", "card_id": card["id"],
            "updated_at": hub.now(),
        }
    )  # fmt: skip
    s.client.portal.call(hub.item_put, item)  # pyright: ignore[reportOptionalMemberAccess]
    tile = next(t for t in s.client.get("/m/api/agents").json() if t["id"] == aid)
    assert tile["needs_you"] == 1  # one task, not the card plus its item


# tz: F11-5
def test_the_custom_agent_has_only_its_allowed_propose_tools(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, builder()[0], lambda: aid, call_through=False)
    aid = _create(s, allowed_actions=[])
    _ask(s)
    assert "propose_reply" not in rec.tool_names[0]  # no reply tool: no card at all
    assert s.queue() == []
    assert all(
        n.startswith(("read_", "my_", "now", "finish", "call_user")) for n in rec.tool_names[0]
    )


# tz: F11-5
def test_an_agent_that_hands_the_case_over_leaves_a_note_for_the_user_and_no_card(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, builder()[0], lambda: aid)
    aid = _create(s)
    seen: list[list[str]] = []

    async def run(**kw: Any) -> Any:  # a model that calls call_user, then finishes alone
        rec.systems.append(kw["system"])
        seen.append([t.name for t in kw["tools"]])
        tool = next(t for t in kw["tools"] if t.name == "call_user")
        assert tool.kind == "read"  # a note: no write, no propose
        await tool.run({"reason": "Просят скидку: " + "очень " * 20})
        return None

    s.rt.run = run  # type: ignore[method-assign]
    with s.ws() as ws:
        ws.receive_json()
        _ask(s, "дайте скидку 30%")
        item = frames_until(ws, "item.upsert")[-1]["payload"]
        tiles = frames_until(ws, "agents")[-1]["payload"]["agents"]
        tile = next(t for t in tiles if t["id"] == aid)
    assert (
        item["agent_id"] == aid and item["state"] == "needs_you" and item["with"] == "Sam Karimov"
    )
    assert item["line"].startswith("Просят скидку") and len(item["line"]) <= 46
    assert "дайте скидку" not in json.dumps(item, ensure_ascii=False)  # INV-5
    assert tile["needs_you"] == 1 and tile["line"] == "1 needs you" and item["line"] != tile["line"]
    assert s.queue() == [] and s.tg.sent == []  # INV-1: no card, nothing sent
    assert "call_user" in rec.systems[0] and "call_user" in seen[0]


def test_a_custom_agent_that_proposes_nothing_still_tells_the_user(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    _use(s, builder()[0], lambda: aid, call_through=False)
    aid = _create(s)
    with s.ws() as ws:
        ws.receive_json()
        _ask(s)
        item = frames_until(ws, "item.upsert")[-1]["payload"]
    assert item["state"] == "needs_you" and item["line"] == "The agent hands this to you"


async def test_the_inbox_has_no_call_user_and_a_custom_run_gets_the_note() -> None:
    inp = series("скидку обсуждать не будем?")
    c = FakeClient(
        reply(
            use("call_user", "t1", reason="Про скидку"), use("finish", "t2", gist="", proposal="")
        )
    )
    agent = InboxAgent(ClaudeRuntime(c, "m"), FakeReader(), Settings(), lambda: NOW)  # type: ignore[call-arg,arg-type]
    d = await agent.run(inp, agent_id="a1", actions=["reply"])
    assert d is not None and d.call_user == "Про скидку" and d.actions == []
    names = [t["name"] for t in c.messages.calls[0]["tools"]]
    assert "call_user" in names
    c2 = FakeClient(reply(use("finish", "t2", gist="", proposal="")))
    await InboxAgent(ClaudeRuntime(c2, "m"), FakeReader(), Settings(), lambda: NOW).run(inp)  # type: ignore[call-arg,arg-type]
    assert "call_user" not in [t["name"] for t in c2.messages.calls[0]["tools"]]


# tz: F11-5
@pytest.mark.parametrize("agent_id", ["inbox", "a1"])
async def test_the_agent_prompt_names_the_interface_language(agent_id: str) -> None:
    inp = series("hi")
    for lang, who in (("ru", "Russian"), ("en", "English")):
        c = FakeClient(reply(use("finish", "t", gist="", proposal="")))
        st = Settings(NOD_LANG=lang)  # type: ignore[call-arg]
        await InboxAgent(ClaudeRuntime(c, "m"), FakeReader(), st, lambda: NOW).run(  # type: ignore[arg-type]
            inp, agent_id=agent_id
        )
        system = c.messages.calls[0]["system"][0]["text"]
        assert f"Interface language: {who}" in system
        assert "written in English" not in system  # the old hardcoded language is gone


# tz: F11-5
def test_a_scope_that_does_not_fit_leaves_the_message_to_the_inbox(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, builder()[0], lambda: aid)
    aid = _create(s, scope={"kind": "chats", "chat_ids": ["999"], "chat_names": [], "topic": ""})
    _ask(s)
    assert s.triaged[0].agents == ()  # chat 7 is not in its list
    assert s.queue()[0].get("agent_id") in (None, "inbox")
    assert "Отвечай клиентам" not in rec.systems[0]


# tz: F11-5
def test_an_excluded_chat_costs_no_call_and_a_paused_agent_is_not_called(
    make_series: Callable[..., Series],
) -> None:
    s = make_series(chat_blocklist=["sam"])  # INV-6: the exclusion comes first
    _login(s)
    aid = ""
    _use(s, builder()[0], lambda: aid)
    aid = _create(s)
    _ask(s)
    assert s.triaged == [] and s.rt.users == []  # no triage, no agent

    s = make_series()
    _login(s)
    rec = _use(s, builder()[0], lambda: aid)
    aid = _create(s)
    assert s.client.patch(f"/m/api/agents/{aid}", json={"paused": True}).status_code == 200
    _ask(s)
    assert s.triaged[0].agents == ()  # a paused agent is not offered to triage
    assert all("Отвечай клиентам" not in x for x in rec.systems)  # and never prompted
    tile = next(t for t in s.client.get("/m/api/agents").json() if t["id"] == aid)
    assert tile["paused"] is True


# tz: F11-5
def test_an_agent_paused_while_triage_runs_makes_no_call(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, builder()[0], lambda: aid)
    aid = _create(s)

    async def pause_then_pick(inp: Any) -> TriageResult:
        await _hub(s).book.patch(aid, {"paused": True}, _hub(s).now())
        return TriageResult(needs_action=True, reason="r", kind="question", agent=aid)

    s.ingest.triage_fn = pause_then_pick
    _ask(s)
    assert all("Отвечай клиентам" not in x for x in rec.systems)


# tz: F12-1, F12-2
def test_voice_edit_rewrites_the_agent_redrafts_the_card_and_rolls_back(
    make_series: Callable[..., Series],
) -> None:
    stt = FakeStt("пиши суше, без извинений")
    s = make_series(stt=stt)
    _login(s)
    edit = json.dumps(
        {"new_instruction": "Отвечай сухо.", "new_rules": ["без извинений"],
         "toast": "Писать сухо, без извинений"}
    )  # fmt: skip
    aid = ""
    rec = _use(s, builder(edit)[0], lambda: aid)
    aid = _create(s)
    with s.ws() as ws:
        ws.receive_json()
        _ask(s)
        old = frames_until(ws, "card.new")[-1]["payload"]
        s.rt.reply = "сухо: 5 тысяч, 2 недели"
        ws.send_json(
            {"type": "audio.start",
             "payload": {"purpose": "command", "context": aid, "sample_rate": 16000}}
        )  # fmt: skip
        ws.send_bytes(b"\x00\x20" * 320)  # loud: silence is dropped
        ws.send_json({"type": "audio.end", "payload": {}})
        frames = frames_until(ws, "agent.edited")
        assert not any(f["type"] == "card.update" for f in frames)  # edited does not wait (#6)
        edited = frames[-1]["payload"]
        assert edited["toast"] == "Писать сухо, без извинений" and "card_id" not in edited
        frames = frames_until(ws, "card.update") + frames_until(ws, "card.update")
    updates = [f["payload"] for f in frames if f["type"] == "card.update"]
    assert [u["status"] for u in updates] == ["thinking", "pending"]
    assert updates[-1]["id"] == old["id"] and updates[-1]["preview"] == "сухо: 5 тысяч, 2 недели"
    assert "Отвечай сухо." in rec.systems[-1]  # the new instruction drove the redraft
    assert [q["preview"] for q in s.queue()] == ["сухо: 5 тысяч, 2 недели"]  # INV-8, one card
    assert s.tg.sent == []

    d = s.client.get(f"/m/api/agents/{aid}").json()
    assert d["spec"]["instruction"] == "Отвечай сухо." and d["spec"]["rules"] == ["без извинений"]
    (h,) = d["history"]
    assert h["source"] == "glasses" and h["summary"] == "Писать сухо, без извинений"
    assert h["before"]["instruction"].startswith("Отвечай клиентам")

    back = s.client.post(f"/m/api/agents/{aid}/rollback/{h['id']}")
    assert back.status_code == 200
    d = back.json()
    assert d["spec"]["instruction"].startswith("Отвечай клиентам")  # F12-2
    assert d["spec"]["rules"] == ["без извинений"]
    assert [x["source"] for x in d["history"]] == ["phone", "glasses"]  # the rollback is logged
    assert s.client.post(f"/m/api/agents/{aid}/rollback/nope").status_code == 404


# tz: F12-1
def test_voice_edit_is_refused_while_paused_or_without_ai_or_for_an_unknown_agent(
    make_series: Callable[..., Series],
) -> None:
    s = make_series(stt=FakeStt("x"))
    _login(s)
    start = {"purpose": "command", "context": "nope", "sample_rate": 16000}
    with s.ws() as ws:
        ws.receive_json()
        ws.send_json({"type": "audio.start", "payload": start})  # no builder: no AI key
        assert frames_until(ws, "error")[-1]["payload"]["message"] == "ai_off"
        _hub(s).ctl.builder = builder()[0]
        ws.send_json({"type": "audio.start", "payload": start})
        assert frames_until(ws, "error")[-1]["payload"]["code"] == "unknown_agent"
        ws.send_json({"type": "agent.set", "payload": {"state": "paused"}})
        ws.send_json({"type": "audio.start", "payload": start | {"context": "home"}})
        assert frames_until(ws, "error")[-1]["payload"]["message"] == "paused"


# tz: F11-1, F11-2, F30-1 (glasses path = the F30 factory), F30-3, F30-4
def test_voice_at_home_gives_a_draft_and_a_tap_creates_the_agent(
    make_series: Callable[..., Series],
) -> None:
    from nod.adapters.tg_client import Dialog, RecentMessage
    from nod.chat_policy import ChatInfo

    s = make_series(stt=FakeStt("агент для клиентов про цены"))
    _login(s)
    hub = _hub(s)
    hub.ctl.builder = builder(factory_json(questions=4), json.dumps({"hits": [0, 1]}))[0]
    s.tg.infos["1"] = ChatInfo("private", 1, 1, ())
    s.tg.all_dialogs.append(Dialog("1", "Alina", "private"))
    s.tg.history["1"] = [RecentMessage("A", "Сколько стоит?", False, 1)] * 2
    hub.link.client, hub.link.state = s.tg, "connected"  # pyright: ignore[reportAttributeAccessIssue]
    hub.ctl.dialogs = s.tg.list_dialogs
    with s.ws() as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start",
             "payload": {"purpose": "command", "context": "home", "sample_rate": 16000}}
        )  # fmt: skip
        ws.send_bytes(b"\x00\x20" * 320)  # loud: silence is dropped
        ws.send_json({"type": "audio.end", "payload": {}})
        d = frames_until(ws, "agent.draft")[-1]["payload"]
        assert d["spec"]["name"] == "Клиенты" and "scope" in d["assumed"]
        assert [q["slot"] for q in d["questions"]] == ["where", "allowed", "when", "never"]
        assert set(d["understood"]) == {"where", "does", "calls"}
        assert "scope" not in d["questions"][0]["options"][1]  # optional means absent, not null
        assert d["persona"]["avatar"]["key"] == "seller"  # F30-3: the persona comes with the draft
        assert d["trial"] == {"count": 2, "scanned": 2}  # F30-4: numbers only, no texts (INV-5)
        before = len(s.client.get("/m/api/agents").json())  # nothing is created by a draft
        assert before == 2

        async def ran(_spec: AgentSpec) -> tuple[dict[str, Any], None]:  # no Telegram on this stand
            return {"count": 1, "scanned": 1, "examples": []}, None

        _hub(s).ctl.try_out = ran  # type: ignore[method-assign]  # the answers changed the spec
        ws.send_json(
            {"type": "agent.create",
             "payload": {"draft_id": d["draft_id"], "answers": [{"question": 1, "option": 0}]}}
        )  # fmt: skip
        frames = frames_until(ws, "agents")
        created = next(f for f in frames if f["type"] == "agent.created")["payload"]
        tiles = frames[-1]["payload"]["agents"]
        assert len(tiles) == before + 1
        mine = next(t for t in tiles if t["id"] == created["agent_id"])
        assert mine["display_mode"] == "compact"  # the answer to question 2 applied
        ws.send_json(
            {"type": "agent.create", "payload": {"draft_id": d["draft_id"], "answers": []}}
        )  # a draft is single use
        assert frames_until(ws, "error")[-1]["payload"]["code"] == "unknown_draft"
    got = s.client.get(f"/m/api/agents/{created['agent_id']}").json()
    assert got["kind"] == "custom" and got["created_via"] == "voice" and got["enabled"]
    assert got["persona"]["avatar"]["key"] == "seller"  # the agent wears the persona of the draft


# tz: F11-3, F12-3
def test_phone_draft_create_patch_and_delete(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    c = s.client
    assert c.post("/m/api/agents/draft", json={"text": "агент"}).status_code == 503  # no AI key
    _hub(s).ctl.builder = builder(draft_json())[0]
    got = c.post("/m/api/agents/draft", json={"text": "агент"})
    assert got.status_code == 200 and got.json()["spec"]["name"] == "Клиенты"
    assert c.post("/m/api/agents", json={"spec": spec_json()}).status_code == 409  # no trial
    assert c.post("/m/api/agents", json={"spec": spec_json()}).json()["detail"] == "trial_required"
    aid = _create(s)
    assert c.post("/m/api/agents", json={"spec": spec_json()}).status_code == 409  # name is taken
    assert (
        c.post("/m/api/agents", json={"spec": spec_json("Свой", icon_key="inbox")}).status_code
        == 422
    )

    r = c.patch(
        f"/m/api/agents/{aid}",
        json={
            "instruction": "Новая инструкция",
            "display_mode": "prompter",
            "access": ["projects"],
        },
    )
    d = r.json()
    assert d["spec"]["display_mode"] == "prompter" and d["spec"]["access"] == ["projects"]
    assert [(h["source"], h["summary"]) for h in d["history"]] == [("phone", "Instruction changed")]
    assert c.patch(f"/m/api/agents/{aid}", json={"nope": 1}).status_code == 422
    for trg in ("schedule", "command"):  # nothing fires them yet: the phone cannot set them
        assert c.patch(f"/m/api/agents/{aid}", json={"triggers": [trg]}).status_code == 422
    assert c.patch("/m/api/agents/zzz", json={"paused": True}).status_code == 404
    assert c.get("/m/api/agents/zzz").status_code == 404

    assert c.delete("/m/api/agents/inbox").status_code == 409  # base agents stay
    assert c.delete(f"/m/api/agents/{aid}").status_code == 204
    assert aid not in [t["id"] for t in c.get("/m/api/agents").json()]
    assert c.delete(f"/m/api/agents/{aid}").status_code == 404


# tz: F12-3
def test_access_toggles_really_change_what_the_agent_can_read(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = _create(s)
    hub = _hub(s)

    def readable() -> list[str]:
        assert s.client.portal is not None
        return s.client.portal.call(hub.memory.access, aid)  # type: ignore[union-attr]

    assert readable() == []  # a new agent reads nothing until the user allows it
    s.client.patch(f"/m/api/agents/{aid}", json={"access": ["projects", "people"]})
    assert readable() == ["people", "projects"]
    s.client.patch(f"/m/api/agents/{aid}", json={"access": ["projects"]})
    assert readable() == ["projects"]
    s.client.patch(f"/m/api/agents/{aid}", json={"access": []})
    assert readable() == []
    # the inbox keeps its default until the user changes it, and never reads `about`
    s.client.patch("/m/api/agents/inbox", json={"access": ["about", "style"]})
    assert s.client.portal.call(hub.memory.access, "inbox") == ["style"]  # type: ignore[union-attr]


# tz: F12-3
def test_phone_routes_of_agents_need_a_session(make_series: Callable[..., Series]) -> None:
    c = make_series().client
    for call in (
        c.get("/m/api/agents"), c.get("/m/api/agents/inbox"),
        c.post("/m/api/agents/draft", json={"text": "x"}),
        c.post("/m/api/agents", json={"spec": spec_json()}),
        c.patch("/m/api/agents/inbox", json={"paused": True}),
        c.delete("/m/api/agents/inbox"), c.post("/m/api/agents/inbox/rollback/x"),
    ):  # fmt: skip
        assert call.status_code == 401


# tz: F14
def test_tiles_carry_the_display_mode_and_errands_is_compact(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    with s.ws() as ws:
        tiles = {t["id"]: t for t in ws.receive_json()["payload"]["agents"]}
    assert (tiles["inbox"]["display_mode"], tiles["errands"]["display_mode"]) == (
        "cards",
        "compact",
    )


# ── routing pieces, in isolation ─────────────────────────────────────────────────────────────
# tz: F11-5
async def test_triage_gets_the_agent_descriptions_and_must_answer_the_agent() -> None:
    inp = series("сколько стоит лендинг?")
    inp = replace(inp, agents=(AgentBrief(id="a1", name='Кл"иенты', about="цены и сроки"),))
    verdict = json.dumps({"needs_action": True, "reason": "r", "kind": "question", "agent": "a1"})
    c = FakeClient(reply(text(verdict), stop="end_turn"))
    r = await triage(c, "haiku", inp, 5)  # type: ignore[arg-type]
    assert r.agent == "a1"
    call = c.messages.calls[0]
    body = call["messages"][0]["content"]
    assert '<agent id="a1" name="Кл&quot;иенты">цены и сроки</agent>' in body  # escaped data
    assert '<agent id="inbox">' in body and body.index("<agents>") < body.index("<chat")
    assert "agent" in call["output_config"]["format"]["schema"]["required"]
    assert "whose job" in call["system"][0]["text"]  # route by what the agent does
    plain = FakeClient(reply(text(verdict), stop="end_turn"))
    await triage(plain, "haiku", series("hi"), 5)  # type: ignore[arg-type]
    assert "<agents>" not in plain.messages.calls[0]["messages"][0]["content"]  # as before


# tz: F11-5
async def test_which_custom_agents_may_take_a_chat() -> None:
    db = await open_db(":memory:")
    book = AgentBook(UserDb(db, OWNER_ID), "en")
    now = datetime(2026, 11, 26, 9, tzinfo=UTC)

    async def make(name: str, **over: Any) -> str:
        spec = AgentSpec.model_validate(spec_json(name, **over))
        return (await book.create(spec, "phone", now)).id

    async def ids(chat_id: str, title: str, private: bool) -> list[str]:
        return [b.id for b in await book.routable(chat_id, title, private)]

    priv = await make("Личные", scope={"kind": "all_private"})
    chats = {"kind": "chats", "chat_ids": ["-5"], "chat_names": ["Team"]}
    named = await make("Работа", scope=chats)
    topic = await make("Темы", scope={"kind": "topic", "topic": "цены"})
    cmd = await make("Голос", triggers=["command"])
    assert await ids("7", "Sam", True) == [priv, topic]  # a private chat
    about = {b.id: b.about for b in await book.routable("7", "Sam", True)}
    assert "цены и сроки" in about[priv]  # what the agent DOES, not only when it calls the user
    assert about[priv].endswith("Жалобы и спорное")  # when_to_call stays as an extra hint
    assert about[topic] == "цены. Жалобы и спорное"
    assert await ids("-5", "x", False) == [named, topic]  # a listed chat by id
    assert await ids("-9", "team", False) == [named, topic]  # by name, any case
    assert await ids("-9", "News", False) == [topic]  # a group that is not listed
    assert await ids("8", "team", True) == [priv, topic]  # a private chat never by name alone
    assert cmd not in await ids("7", "Sam", True)  # no `message` trigger
    await book.patch(topic, {"paused": True}, now)
    assert topic not in await ids("7", "Sam", True)
    await db.close()


# tz: F12-3
def test_about_is_never_stored_for_an_agent_and_the_inbox_pause_stops_calls(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = _create(s, access=["about", "people"])
    assert s.client.get(f"/m/api/agents/{aid}").json()["spec"]["access"] == ["people"]
    r = s.client.patch(f"/m/api/agents/{aid}", json={"access": ["about"]})
    assert r.json()["spec"]["access"] == []  # one truth: `about` is not an agent's to read
    assert s.client.patch("/m/api/agents/errands", json={"paused": True}).status_code == 409

    assert s.client.patch("/m/api/agents/inbox", json={"paused": True}).status_code == 200
    assert s.client.patch(f"/m/api/agents/{aid}", json={"paused": True}).status_code == 200
    rec = _use(s, builder()[0])
    _ask(s)
    assert s.triaged == [] and rec.systems == []  # nobody left to call: no triage, no agent call


# tz: F12-1
async def test_the_errands_agent_gets_the_users_standing_orders() -> None:
    c = FakeClient(reply(use("finish", "f", gist="g", proposal="p")))
    s = Settings(NOD_AGENT_MAX_ITERATIONS=6)  # type: ignore[call-arg]

    async def fb(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
        return []

    async def standing() -> str:
        return "\n\nStanding orders: be brief"

    agent = ErrandsAgent(
        ClaudeRuntime(c, "m"),
        FakeReader(),
        fb,
        s,
        lambda: NOW,
        "",
        None,
        standing,  # type: ignore[arg-type]
    )
    await agent.run(ErrandInput("42", "Alina", "agree on Saturday", "start"))
    assert "Standing orders: be brief" in str(c.messages.calls[0]["system"])


# tz: F11-2 (review CP4 #4)
def test_a_taken_name_keeps_the_draft_for_a_retry(make_series: Callable[..., Series]) -> None:
    s = make_series(stt=FakeStt("агент для клиентов"))
    _login(s)
    _hub(s).ctl.builder = builder(factory_json())[0]
    _create(s)  # «Клиенты» is taken
    with s.ws() as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start",
             "payload": {"purpose": "command", "context": "home", "sample_rate": 16000}}
        )  # fmt: skip
        ws.send_bytes(b"\x00\x20" * 320)  # loud: silence is dropped
        ws.send_json({"type": "audio.end", "payload": {}})
        d = frames_until(ws, "agent.draft")[-1]["payload"]
        _hub(s).ctl.trialed.add(d["draft_id"])  # the trial ran (this stand has no Telegram)
        for _ in range(2):  # the second tap must still find the draft
            ws.send_json(
                {"type": "agent.create", "payload": {"draft_id": d["draft_id"], "answers": []}}
            )
            err = frames_until(ws, "error")[-1]["payload"]
            assert err["code"] == "bad_request" and err["message"] == "name is taken"


# tz: INV-7 (review CP4 #5)
@pytest.mark.parametrize("how", ["global", "agent"])
def test_a_pause_that_comes_while_redraft_waits_for_the_chat_lock_stops_it(
    make_series: Callable[..., Series], how: str
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, builder()[0], lambda: aid)
    aid = _create(s)
    _ask(s)
    assert len(s.queue()) == 1
    runs = len(rec.systems)
    hub, ing = _hub(s), s.ingest

    async def go() -> str | None:
        chat = next(iter(ing._parts.values()))[0].chat_id  # pyright: ignore[reportPrivateUsage,reportAttributeAccessIssue]
        async with ing._locks.setdefault(chat, asyncio.Lock()):  # pyright: ignore[reportPrivateUsage,reportAttributeAccessIssue]
            task = asyncio.ensure_future(ing.redraft(aid))  # type: ignore[attr-defined]
            await asyncio.sleep(0)  # it runs up to the lock and waits there
            if how == "global":
                hub.agent = "paused"
            else:
                await hub.book.patch(aid, {"paused": True}, hub.now())
        return await task

    assert s.client.portal.call(go) is None  # pyright: ignore[reportOptionalMemberAccess]
    assert len(rec.systems) == runs  # no model call
    assert [q["status"] for q in s.queue()] == ["pending"]  # and the card never went thinking


# tz: F12-3 (review CP4 #10)
def test_deleting_an_agent_also_ends_its_card_that_is_being_redrafted(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    _use(s, builder()[0], lambda: aid)
    aid = _create(s)
    _ask(s)
    hub = _hub(s)
    (card,) = s.queue()
    assert s.client.portal.call(hub.queue.begin_edit, card["id"]) is not None  # type: ignore[union-attr]
    assert s.client.delete(f"/m/api/agents/{aid}").status_code == 204
    after = s.client.portal.call(hub.queue.get, card["id"])  # type: ignore[union-attr]
    assert after is not None and after.status == "skipped" and s.tg.sent == []


# tz: F16-1 (review CP4 #1)
def test_the_inbox_switch_is_the_global_pause_and_a_custom_pause_stays_its_own(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    hub, aid = _hub(s), _create(s)

    def restart() -> Hub:
        again = Hub(hub.db, hub.queue, hub.ports, hub.settings, hub.now)
        s.client.portal.call(again.load_pause)  # pyright: ignore[reportOptionalMemberAccess]
        return again

    assert s.client.patch("/m/api/agents/inbox", json={"paused": True}).status_code == 200
    assert hub.agent == "paused" and restart().agent == "paused"  # phone and server agree
    assert s.client.get("/m/api/pause").json() == {"paused": True}
    assert s.client.patch("/m/api/agents/inbox", json={"paused": False}).status_code == 200
    assert hub.agent == "live" and restart().agent == "live"

    assert s.client.patch(f"/m/api/agents/{aid}", json={"paused": True}).status_code == 200
    assert hub.agent == "live" and restart().agent == "live"  # its own flag pauses only itself
    tiles = {t["id"]: t.get("paused") for t in s.client.get("/m/api/agents").json()}
    assert tiles == {"inbox": None, "errands": None, aid: True}


def test_a_long_calling_condition_is_kept_on_two_lines_not_cut_at_one() -> None:
    """S11 (gate CP5 UX): "calls" is a prefix + the user's condition; it may take two lines."""
    from nod.agent.spec import Understood

    cond = "Зову тебя: когда клиент просит скидку или новый срок сдачи"  # 58 > 46
    u = Understood(where="Все личные чаты", does="Отвечаю", calls=cond)
    assert u.calls == cond


def test_persona_patch_changes_the_tile_character(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    c = s.client
    _hub(s).ctl.builder = builder(draft_json())[0]
    aid = _create(s)

    def mine() -> dict[str, Any]:
        return next(t for t in c.get("/m/api/agents").json() if t["id"] == aid)

    assert mine().get("character") is None  # no hero chosen: the type decides
    persona = {"avatar": {"kind": "hero", "key": "scout"}, "temper": "business"}
    assert c.patch(f"/m/api/agents/{aid}", json={"persona": persona}).status_code == 200
    assert mine()["character"] == "scout"
    with s.ws() as ws:
        ws.receive_json()  # hello
        built = {"avatar": {"kind": "built", "parts": {"head": "a"}}, "temper": "business"}
        assert c.patch(f"/m/api/agents/{aid}", json={"persona": built}).status_code == 200
        tiles = frames_until(ws, "agents")[-1]["payload"]["agents"]
        assert next(t for t in tiles if t["id"] == aid).get("character") is None


# tz: F31b-1 (the tile carries the built face, the glasses draw it on every screen)
def test_the_tile_carries_the_built_avatar_parts(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    c = s.client
    _hub(s).ctl.builder = builder(draft_json())[0]
    aid = _create(s)
    with s.ws() as ws:
        ws.receive_json()  # hello
        face = {"kind": "built", "parts": {"head": "a", "eyes": "b"}, "seed": 3}
        body = {"persona": {"avatar": face, "temper": "business"}}
        assert c.patch(f"/m/api/agents/{aid}", json=body).status_code == 200
        tiles = frames_until(ws, "agents")[-1]["payload"]["agents"]
    mine = next(t for t in tiles if t["id"] == aid)
    assert mine["avatar"]["parts"] == {"head": "a", "eyes": "b"} and mine["avatar"]["seed"] == 3


def test_the_tile_avatar_has_no_nulls_on_the_wire(make_series: Callable[..., Series]) -> None:
    """Optional means absent: a null in avatar (key/parts) fails the plugin zod, the whole frame drops."""
    s = make_series()
    _login(s)
    c = s.client
    _hub(s).ctl.builder = builder(draft_json())[0]
    aid = _create(s)
    with s.ws() as ws:
        ws.receive_json()  # hello
        hero = {"avatar": {"kind": "hero", "key": "scout"}, "temper": "business"}
        assert c.patch(f"/m/api/agents/{aid}", json={"persona": hero}).status_code == 200
        tiles = frames_until(ws, "agents")[-1]["payload"]["agents"]
    mine = next(t for t in tiles if t["id"] == aid)
    assert None not in mine["avatar"].values()


# tz: F30-4 (gatekeeper gate C: the glasses path swallowed a failed trial and hired anyway)
@pytest.mark.parametrize(
    ("telegram", "reason"), [(False, "telegram_off"), (True, "model"), (True, "empty")]
)
def test_the_glasses_cannot_hire_a_draft_without_a_trial_run(
    make_series: Callable[..., Series], telegram: bool, reason: str
) -> None:
    from nod.adapters.tg_client import Dialog, RecentMessage
    from nod.chat_policy import ChatInfo

    s = make_series(stt=FakeStt("агент для клиентов"))
    _login(s)
    hub = _hub(s)
    hub.ctl.builder = builder(factory_json(), "not json")[0]  # the judge's answer is garbage
    hub.link.client = None  # pyright: ignore[reportAttributeAccessIssue]
    if telegram:
        s.tg.infos["1"] = ChatInfo("private", 1, 1, ())
        s.tg.all_dialogs.append(Dialog("1", "Alina", "private"))
        at = hub.now() - timedelta(hours=49 if reason == "empty" else 1)  # 48 h window
        s.tg.history["1"] = [RecentMessage("A", "Сколько стоит?", False, 1, at)] * 2
        hub.link.client, hub.link.state = s.tg, "connected"  # pyright: ignore[reportAttributeAccessIssue]
        hub.ctl.dialogs = s.tg.list_dialogs
    before = len(s.client.get("/m/api/agents").json())
    with s.ws() as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start",
             "payload": {"purpose": "command", "context": "home", "sample_rate": 16000}}
        )  # fmt: skip
        ws.send_bytes(b"\x00\x20" * 320)
        ws.send_json({"type": "audio.end", "payload": {}})
        d = frames_until(ws, "agent.draft")[-1]["payload"]
        assert d.get("trial_error") == reason and "trial" not in d
        for _ in range(2):  # the draft stays shown; every tap is refused the same way
            ws.send_json(
                {"type": "agent.create", "payload": {"draft_id": d["draft_id"], "answers": []}}
            )
            assert frames_until(ws, "error")[-1]["payload"]["code"] == "trial_required"
    assert len(s.client.get("/m/api/agents").json()) == before  # nothing was created
