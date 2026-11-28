"""F29-2 «the first minute»: numbers on a fixture «yesterday», the F27 gate, the agents toggles."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, Literal

import httpx
import pytest
from fastapi import FastAPI

from nod.adapters.tg_client import Dialog, RecentMessage
from nod.agents import AgentBook
from nod.chat_policy import ChatInfo
from nod.chat_rules import ChatRules
from nod.db import OWNER_ID, UserDb, open_db
from nod.first_minute import KEYS, Counts, build_first_minute_router, spec_of, suggest
from nod.phone_text import TEXT
from nod.settings import Settings
from tests.fake_tg import FakeTg

NOW = datetime(2026, 11, 27, 9, tzinfo=UTC)
CANARY = "CANARY-NOT-FOR-READING?"


def m(text: str, mine: bool = False) -> RecentMessage:
    return RecentMessage("X", text, mine, 1)


def yesterday(tg: FakeTg) -> None:
    """Allowed: two private chats and the group «Team». Not allowed: a blocklisted private chat
    and a group nobody listed; both hold a question that would change every number."""
    for cid, kind, title, msgs in (
        ("1", "private", "Alina", [
            m("Сколько стоит?"), m("ок, спасибо"), m("Созвонимся завтра в 15:00?"),
            m("Пришлю презентацию завтра", True), m("Пришли, пожалуйста, договор"),
        ]),
        ("2", "private", "Bob", [m("привет"), m("👍")]),
        ("3", "group", "Team", [m("Всем привет")]),
        ("9", "private", "Blocked", [m(CANARY), m(CANARY)]),
        ("8", "group", "Strangers", [m(CANARY)]),
        ("7", "private", "Muted", [m(CANARY)]),  # denied by a rule on the phone, not by a list
    ):  # fmt: skip
        tg.infos[cid] = ChatInfo(kind, int(cid), int(cid) if kind == "private" else -int(cid), ())  # type: ignore[arg-type]
        tg.all_dialogs.append(Dialog(cid, title, kind))  # type: ignore[arg-type]
        tg.history[cid] = msgs


async def world(lang: Literal["en", "ru"] = "ru") -> tuple[httpx.AsyncClient, Any, list[str]]:
    conn = await open_db(":memory:")
    db = UserDb(conn, OWNER_ID)
    s = Settings(  # pyright: ignore[reportCallIssue]
        _env_file=None, db_path=":memory:", ui_lang=lang,  # pyright: ignore[reportCallIssue]
        chat_blocklist=["9"], group_allowlist=["3"],
    )  # fmt: skip
    rules = ChatRules(db, s)
    await rules.seed()
    await rules.set("7", "block", "Muted")
    tg = FakeTg(True)
    yesterday(tg)
    reads: list[str] = []
    original = tg.recent_messages

    async def spy(chat_id: str, limit: int) -> list[RecentMessage]:
        reads.append(chat_id)
        return await original(chat_id, limit)

    tg.recent_messages = spy  # type: ignore[method-assign]
    book = AgentBook(db, lang)
    pushed: list[int] = []

    async def create(spec: Any, via: Literal["voice", "phone"]) -> Any:
        return await book.create(spec, via, NOW)

    async def push() -> None:
        pushed.append(1)

    hub = SimpleNamespace(
        book=book, db=db, settings=s, rules=rules, push_agents=push, pushed=pushed, tg=tg,
        link=SimpleNamespace(client=tg, connected=True),
        ctl=SimpleNamespace(builder=None, dialogs=tg.list_dialogs, create=create),
    )  # fmt: skip
    app = FastAPI()
    app.state.hub = hub
    app.include_router(build_first_minute_router(lambda r: r.app.state.hub), prefix="/m/api")
    return (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t"),
        hub,
        reads,
    )


U = "/m/api/onboarding/first-minute"


# tz: F29-2
async def test_the_numbers_of_yesterday_are_whole_and_exact() -> None:
    c, _, _ = await world()
    r = await c.get(U)
    assert r.status_code == 200
    d = r.json()
    assert (d["total"], d["not_needed"], d["would_answer"], d["promises"]) == (7, 4, 3, 1)
    assert all(type(d[k]) is int for k in ("total", "not_needed", "would_answer", "promises"))
    assert d["suggestions"][0]["key"] == "clients"  # 3 questions: the strongest
    assert 2 <= len(d["suggestions"]) <= 3
    assert all(s["title"] and s["why"] for s in d["suggestions"])


# tz: F29-2, F27
async def test_a_chat_the_rules_forbid_is_not_counted_and_not_read() -> None:
    c, _, reads = await world()
    d = (await c.get(U)).json()
    assert d["total"] == 7  # the nine canary messages of the forbidden chats are not in it
    assert "9" not in reads  # the blocklist costs no request at all
    assert "7" not in reads and "8" not in reads  # nor does a deny rule or an unlisted group
    assert CANARY not in (await c.get(U)).text


async def test_only_numbers_leave_the_module() -> None:
    c, _, _ = await world()
    body = (await c.get(U)).text
    for word in ("Сколько стоит", "презентацию", "договор", "привет"):
        assert word not in body


async def test_telegram_off_is_503_not_a_fake_zero() -> None:
    c, hub, _ = await world()
    hub.link.connected = False
    assert (await c.get(U)).status_code == 503


async def test_no_chats_at_all_is_zeros_and_two_suggestions() -> None:
    c, hub, _ = await world()
    hub.tg.all_dialogs.clear()
    d = (await c.get(U)).json()
    assert (d["total"], d["not_needed"], d["would_answer"], d["promises"]) == (0, 0, 0, 0)
    assert len(d["suggestions"]) == 2


@pytest.mark.parametrize("lang", ["en", "ru"])
async def test_toggles_create_agents_once(lang: Literal["en", "ru"]) -> None:
    c, hub, _ = await world(lang)
    r = await c.post(U + "/agents", json={"keys": ["clients", "groups"]})
    assert r.json() == {"created": ["clients", "groups"], "skipped": []}
    async with hub.db.execute("SELECT name FROM agents WHERE user_id=?", (OWNER_ID,)) as cur:
        names = {r[0] for r in await cur.fetchall()}
    assert {TEXT[lang]["onb5_s_clients"], TEXT[lang]["onb5_s_groups"]} <= names
    again = await c.post(U + "/agents", json={"keys": ["clients"]})
    assert again.json() == {"created": [], "skipped": ["clients"]}  # the name is taken
    assert len(hub.pushed) == 1
    assert (await c.post(U + "/agents", json={"keys": ["nope"]})).status_code == 422


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_every_suggestion_is_a_valid_agent_with_texts(lang: str) -> None:
    for key in KEYS:
        spec = spec_of(key, lang)
        assert spec.instruction.strip() and spec.when_to_call
        assert spec.allowed_actions == ["reply"]  # propose only: the agent never sends (INV-1)
        assert spec.triggers == ["message"]  # nothing fires a schedule yet
    s = suggest(Counts(), lang)
    assert len(s) == 2 and "0" in s[0].why
