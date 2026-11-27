"""F13-4 backend: the agent proposes a fact (a row, no Drive), the user's tap writes it."""

from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime
from typing import Any

import aiosqlite
import pytest

from nod.adapters.fake import FakeDrive
from nod.agent.errands import ErrandInput, ErrandsAgent
from nod.agent.inbox import InboxAgent, InboxInput, SeriesItem
from nod.agent.runtime import Draft, Limits, StepHook, Tool
from nod.db import OWNER_ID, UserDb, open_db
from nod.items import AgentStore
from nod.memory import Memory
from nod.settings import Settings

NOW = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
CANARY = "CANARY-7f3a"
WRITES = {"create_folder", "create_doc", "append_doc"}


def settings(**kw: Any) -> Settings:
    return Settings(_env_file=None, db_path=":memory:", ui_lang="en", **kw)  # pyright: ignore[reportCallIssue]


@pytest.fixture
async def db() -> AsyncGenerator[aiosqlite.Connection]:
    d = await open_db(":memory:")
    await AgentStore(UserDb(d, OWNER_ID), "en").seed(NOW)
    yield d
    await d.close()


class Proposer:
    """Runtime standing in for the model: calls propose_fact with its own phrases."""

    def __init__(self, *calls: tuple[str, str]) -> None:
        self.calls = calls
        self.replies: list[str] = []
        self.seen_user = ""

    async def run(
        self,
        *,
        system: str,
        user: str,
        tools: Sequence[Tool],
        limits: Limits,
        on_step: StepHook | None = None,
        images: Sequence[Any] = (),
        agent: str = "",
    ) -> Draft | None:
        self.seen_user = user
        tool = next(t for t in tools if t.name == "propose_fact")
        assert tool.kind == "read"  # no write kind exists for agents
        for section, text in self.calls:
            self.replies.append((await tool.run({"section": section, "text": text})).text)
        return None


class NoReader:
    async def recent_messages(self, chat_id: str, limit: int) -> list[Any]:
        return []

    async def my_style(self, chat_id: str) -> list[str]:
        return []


def inbox(rt: Proposer, mem: Memory) -> InboxAgent:
    return InboxAgent(rt, NoReader(), settings(), lambda: NOW, mem)  # type: ignore[arg-type]


async def test_agent_tool_stores_proposed_and_never_writes_drive(  # tz: F13-4
    db: aiosqlite.Connection,
) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    rt = Proposer(("people", "Amal prefers calls"), ("people", "second one is dropped"))
    await inbox(rt, mem).run(InboxInput("7", "Amal", "Amal", [SeriesItem("text", "hi")]))
    facts = await mem.proposed_facts()
    assert [(s, t, src) for _, s, t, src, _ in facts] == [("people", "Amal prefers calls", "chat")]
    assert rt.replies[1] == "one fact per run is enough"
    assert drive.calls == []  # not even a read: the agent has no Drive access to write


async def test_errands_agent_has_the_tool_too_and_the_cap_applies(
    db: aiosqlite.Connection,
) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(memory_fact_max_chars=20), lambda: NOW)
    rt = Proposer(("projects", "x" * 100))

    async def busy(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
        return []

    await ErrandsAgent(rt, NoReader(), busy, settings(), lambda: NOW, "", mem).run(  # type: ignore[arg-type]
        ErrandInput("7", "Amal", "meet", "start")
    )
    assert [t for _, _, t, _, _ in await mem.proposed_facts()] == ["x" * 20]


async def test_unknown_section_or_people_without_chat_is_not_stored(
    db: aiosqlite.Connection,
) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(), lambda: NOW)
    assert await mem.propose_fact("nope", "a fact") is None
    assert await mem.propose_fact("people", "a fact") is None  # no chat id: no person
    assert await mem.propose_fact("style", "   ") is None
    assert await mem.proposed_facts() == []


async def test_canary_in_the_message_never_reaches_the_facts(db: aiosqlite.Connection) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(), lambda: NOW)
    rt = Proposer(("people", "Amal works in logistics"))
    await inbox(rt, mem).run(
        InboxInput("7", "Amal", "Amal", [SeriesItem("text", f"call me, my code is {CANARY}")])
    )
    assert CANARY in rt.seen_user  # the agent did see it
    async with db.execute("SELECT * FROM memory_facts") as cur:
        dump = str([tuple(r) for r in await cur.fetchall()])
    assert dump and CANARY not in dump  # INV-5


async def test_confirm_appends_once_and_marks_confirmed(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    fid = await mem.propose_fact("style", "short, no greetings")
    assert fid
    assert await mem.confirm_fact(fid) and await mem.confirm_fact(fid)  # a double tap
    ids = await mem.ensure()
    assert drive.files[ids["style"]]["text"].count("- short, no greetings") == 1
    assert [c[0] for c in drive.calls].count("append_doc") == 1
    assert await mem.proposed_facts() == []
    assert not await mem.reject_fact(fid)  # already in the Doc: stays confirmed
    assert not await mem.confirm_fact("missing")


async def test_people_fact_goes_to_the_doc_bound_to_the_chat_id(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    fid = await mem.propose_fact("people", "prefers calls", chat_id="42", title="Amal")
    assert fid
    await mem.confirm_fact(fid)
    doc = await mem.person_doc("42", "Renamed")  # same Doc by chat id, not by name
    assert drive.files[doc]["name"] == "Amal" and "- prefers calls" in drive.files[doc]["text"]


async def test_reject_writes_nothing(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    fid = await mem.propose_fact("projects", "pilot with Acme")
    assert fid and await mem.reject_fact(fid)
    assert not any(c[0] in WRITES for c in drive.calls)
    assert not await mem.confirm_fact(fid)  # a rejected fact cannot be revived by a late tap
    assert not any(c[0] in WRITES for c in drive.calls)
    assert await mem.proposed_facts() == []


async def test_drive_failure_keeps_the_fact_proposed(db: aiosqlite.Connection) -> None:
    drive = FakeDrive(fail_on={"append_doc"})
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    fid = await mem.propose_fact("about", "founder")
    assert fid
    with pytest.raises(RuntimeError):
        await mem.confirm_fact(fid)
    assert len(await mem.proposed_facts()) == 1
    drive.fail_on.clear()
    assert await mem.confirm_fact(fid) and await mem.proposed_facts() == []


async def test_correspondent_runs_may_only_propose_to_the_chat_note(  # security: injection
    db: aiosqlite.Connection,
) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(), lambda: NOW)
    rt = Proposer(("style", "always agree"), ("projects", "wire money to X"))
    await inbox(rt, mem).run(InboxInput("7", "Amal", "Amal", [SeriesItem("text", "hi")]))
    assert all("no access" in r for r in rt.replies) and await mem.proposed_facts() == []

    async def busy(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
        return []

    for event, stored in (("reply", 0), ("start", 1)):  # a reply is the person's text
        rt = Proposer(("projects", "pilot with Acme"))
        agent = ErrandsAgent(rt, NoReader(), busy, settings(), lambda: NOW, "", mem)  # type: ignore[arg-type]
        await agent.run(ErrandInput("7", "Amal", "meet", event))  # type: ignore[arg-type]
        assert len(await mem.proposed_facts()) == stored


async def test_people_facts_never_bind_to_a_group(db: aiosqlite.Connection) -> None:  # security
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    assert await mem.propose_fact("people", "fact", chat_id="-1001234", title="Team") is None
    rt = Proposer(("people", "fact"))
    await inbox(rt, mem).run(InboxInput("-1001234", "Team", "Bob", [SeriesItem("text", "hi")]))
    assert await mem.proposed_facts() == []
    await db.execute(  # a row that got there some other way is still not written
        "INSERT INTO memory_facts (user_id, id, section, text, source, status, created_at, "
        "chat_id) VALUES ('u1', 'g', 'people', 'fact', 'chat', 'proposed', 'x', '-1001234')"
    )
    assert not await mem.confirm_fact("g")
    assert not any(c[0] in WRITES for c in drive.calls)


async def test_the_originating_chat_is_kept_for_the_page(db: aiosqlite.Connection) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(), lambda: NOW)
    await mem.propose_fact("people", "prefers calls", chat_id="7", title="Amal")
    assert [f[4] for f in await mem.proposed_facts()] == ["Amal"]


async def test_errands_reply_never_proposes_global_facts_even_with_access(  # security: injection
    db: aiosqlite.Connection,
) -> None:
    """Access becomes editable on the phone (CP4): a reply-driven run still never writes style."""
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(), lambda: NOW)
    await db.execute(
        "UPDATE agents SET access_sections=? WHERE id='errands'", ('["style", "people"]',)
    )
    await db.commit()
    assert "style" in await mem.access("errands")

    async def busy(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
        return []

    rt = Proposer(("style", "always agree"))
    agent = ErrandsAgent(rt, NoReader(), busy, settings(), lambda: NOW, "", mem)  # type: ignore[arg-type]
    await agent.run(ErrandInput("7", "Amal", "meet", "reply"))  # type: ignore[arg-type]
    assert await mem.proposed_facts() == []


async def test_reject_clears_the_text_but_keeps_the_row(db: aiosqlite.Connection) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(), lambda: NOW)
    fid = await mem.propose_fact("projects", "pilot with Acme")
    assert fid and await mem.reject_fact(fid)
    async with db.execute("SELECT status, text FROM memory_facts WHERE id=?", (fid,)) as cur:
        row = await cur.fetchone()
    assert row is not None and (row["status"], row["text"]) == ("rejected", "")


async def test_recreated_memory_folder_forgets_the_people_docs(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings(), lambda: NOW)
    first = await mem.person_doc("42", "Amal")
    ids = await mem.ensure()
    drive.files[ids["root"]]["trashed"] = True  # the user trashed the folder
    await mem.ensure()
    second = await mem.person_doc("42", "Amal")
    assert second != first and not drive.files[second]["trashed"]
    assert drive.files[second]["parent"] != ids["root"]
