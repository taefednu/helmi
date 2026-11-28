# ruff: noqa: RUF001  # Russian step texts
import logging
import time
from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import parse_qs, urlsplit

import aiosqlite
import pytest
from fastapi.testclient import TestClient

from nod.adapters.fake import FakeDrive
from nod.adapters.ports import PortNotConnected
from nod.agent.errands import ErrandInput, ErrandsAgent
from nod.agent.inbox import InboxAgent, InboxInput, SeriesItem
from nod.agent.runtime import Draft, Limits, StepHook, Tool
from nod.app import create_app
from nod.db import OWNER_ID, UserDb, open_db
from nod.items import AgentStore
from nod.memory import SECTIONS, Memory
from nod.settings import Settings
from tests.test_google import TOKEN_OK, Google, cfg

NOW = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
SECRET = "my-private-note-zz9"


def settings(lang: Literal["en", "ru"] = "en") -> Settings:
    return Settings(_env_file=None, db_path=":memory:", ui_lang=lang)  # pyright: ignore[reportCallIssue]


@pytest.fixture
async def db() -> AsyncGenerator[aiosqlite.Connection]:
    d = await open_db(":memory:")
    await AgentStore(UserDb(d, OWNER_ID), "en").seed(NOW)
    yield d
    await d.close()


def names(drive: FakeDrive) -> list[str]:
    return sorted(f["name"] for f in drive.files.values())


async def test_ensure_creates_the_structure_once(db: aiosqlite.Connection) -> None:  # F13-1
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings("en"))
    ids = await mem.ensure()
    assert set(ids) == {"root", *SECTIONS, "files"}
    assert names(drive) == sorted(
        ["Helmi Memory", "About me", "How I write", "People", "Projects", "Agents", "Files"]
    )
    root = ids["root"]
    assert all(f["parent"] == root for i, f in drive.files.items() if i != root)
    assert drive.files[ids["people"]]["folder"] and not drive.files[ids["about"]]["folder"]
    before = len(drive.calls)
    assert await mem.ensure() == ids  # a second time: only the aliveness check
    assert [c[0] for c in drive.calls[before:]] == ["is_alive"]


async def test_existing_structure_is_not_overwritten(db: aiosqlite.Connection) -> None:  # F13-1
    drive = FakeDrive()
    ids = await Memory(UserDb(db, OWNER_ID), drive, settings()).ensure()
    drive.files[ids["about"]]["text"] = "edited by the user"
    # a restart: new object, same database
    again = await Memory(UserDb(db, OWNER_ID), drive, settings()).ensure()
    assert again == ids and len(drive.files) == 7
    assert drive.files[ids["about"]]["text"] == "edited by the user"


async def test_trashed_root_is_recreated_and_partial_run_resumes(
    db: aiosqlite.Connection,
) -> None:
    drive = FakeDrive(fail_on={"create_doc"})
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    with pytest.raises(RuntimeError):
        await mem.ensure()  # root made, the first Doc failed
    drive.fail_on.clear()
    ids = await mem.ensure()
    assert len(drive.files) == 7 and len(await _rows(db)) == 7  # no second root
    drive.files[ids["root"]]["trashed"] = True
    assert (await mem.ensure())["root"] != ids["root"]


async def _rows(db: aiosqlite.Connection) -> list[Any]:
    async with db.execute("SELECT * FROM memory_nodes") as cur:
        return list(await cur.fetchall())


async def test_ru_names_by_ui_lang(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    await Memory(UserDb(db, OWNER_ID), drive, settings("ru")).ensure()
    assert "Обо мне" in names(drive) and "Проекты" in names(drive)


async def bind(
    db: aiosqlite.Connection, drive: FakeDrive, mem: Memory, name: str, chat_id: str
) -> None:
    """Map an existing Doc named ``name`` to ``chat_id`` (the fact flow does this on creation)."""
    ids = await mem.ensure()
    (doc,) = [d for d, n in await drive.list_docs(ids["people"]) if n == name]
    await db.execute("INSERT INTO people_docs VALUES (?, ?, ?)", (OWNER_ID, chat_id, doc))


async def test_people_bound_to_chat_id_not_name(db: aiosqlite.Connection) -> None:  # security
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    ids = await mem.ensure()
    doc = await mem.person_doc("42", "Alina")
    assert await mem.person_doc("42", "Renamed") == doc  # stable by chat id
    drive.files[doc]["text"] = "alina-secret"
    assert await mem.read("people", chat_id="42") == "alina-secret"
    # a stranger titled "Alina" in another chat reads nothing; so do a group and no chat
    for other in ("777", "-100123", ""):
        assert await mem.read("people", chat_id=other) == ""
    assert [n for _, n in await drive.list_docs(ids["people"])] == ["Alina"]


async def test_access_defaults_and_column(db: aiosqlite.Connection) -> None:  # F13-2
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings())
    assert await mem.access("inbox") == ["style", "people"]
    assert await mem.access("errands") == ["people", "projects"]
    assert await mem.access("nobody") == []
    await db.execute("UPDATE agents SET access_sections='[\"about\",\"bogus\"]' WHERE id='inbox'")
    assert await mem.access("inbox") == []  # about is never given to the inbox agent
    assert await mem.access("errands", ["about"]) == ["people", "projects"]  # default, minus deny
    await db.execute("UPDATE agents SET access_sections='[\"about\",\"bogus\"]' WHERE id='errands'")
    assert await mem.access("errands") == ["about"]


async def test_tool_reads_allowed_and_refuses_foreign_section(
    db: aiosqlite.Connection,
) -> None:  # F13-2
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    ids = await mem.ensure()
    drive.files[ids["about"]]["text"] = SECRET
    await drive.create_doc("Sam", ids["people"], "Sam: investor")
    await bind(db, drive, mem, "Sam", "1")
    tool = await mem.tool("errands", None, "1")
    assert tool is not None and tool.kind == "read"
    assert tool.input_schema["properties"]["section"]["enum"] == ["people", "projects"]
    assert (await tool.run({"section": "people"})).text == "Sam: investor"
    refused = await tool.run({"section": "about"})
    assert SECRET not in refused.text and "no access" in refused.text
    assert "no access" in (await tool.run({"section": "../x"})).text
    assert "no access" in (await tool.run({})).text
    reads = [c for c in drive.calls if c[0] == "read_doc"]
    assert ids["about"] not in {c[1][0] for c in reads}  # never even fetched


async def test_access_switched_off_after_build_stops_the_tool(db: aiosqlite.Connection) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings())
    tool = await mem.tool("inbox", None)
    assert tool is not None
    await db.execute("UPDATE agents SET access_sections='[\"style\"]' WHERE id='inbox'")
    assert "no access" in (await tool.run({"section": "people"})).text
    await db.execute("UPDATE agents SET access_sections='[]' WHERE id='inbox'")
    assert await mem.tool("inbox", None) is None


async def test_read_emits_steps(db: aiosqlite.Connection) -> None:  # F13-3 backend part
    for lang, step in (("ru", "читаю «Проекты»…"), ("en", "reading “Projects”…")):
        steps: list[str] = []

        async def on_step(t: str, steps: list[str] = steps) -> None:
            steps.append(t)

        mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings(lang))  # type: ignore[arg-type]
        await mem.read("projects", on_step)
        assert steps == [step] and len(step) <= 32


async def test_not_connected_gives_the_model_a_plain_answer(
    db: aiosqlite.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    class Down(FakeDrive):
        async def is_alive(self, file_id: str) -> bool:
            raise PortNotConnected("Google не подключён")

    drive = Down()
    drive.files["x"] = {}
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    await db.execute("INSERT INTO memory_nodes VALUES (?, 'root', 'x')", (OWNER_ID,))
    tool = await mem.tool("inbox", None)
    assert tool is not None
    out = await tool.run({"section": "style"})
    assert "not available" in out.text


async def test_nothing_from_the_notes_is_logged(
    db: aiosqlite.Connection, caplog: pytest.LogCaptureFixture
) -> None:  # INV-5
    caplog.set_level(logging.DEBUG)
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    ids = await mem.ensure()
    drive.files[ids["style"]]["text"] = SECRET
    tool = await mem.tool("inbox", None)
    assert tool is not None
    assert (await tool.run({"section": "style"})).text == SECRET
    assert SECRET not in caplog.text and SECRET not in repr(drive.calls)


async def test_long_section_is_cut(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    s = Settings(_env_file=None, db_path=":memory:", memory_read_max_chars=10)  # pyright: ignore[reportCallIssue]
    mem = Memory(UserDb(db, OWNER_ID), drive, s)
    ids = await mem.ensure()
    drive.files[ids["style"]]["text"] = "x" * 50
    assert await mem.read("style") == "x" * 10


class Capture:
    """Runtime that only records the tools it was given."""

    def __init__(self) -> None:
        self.tools: Sequence[Tool] = []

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
        self.tools = tools
        return None


class NoReader:
    async def recent_messages(self, chat_id: str, limit: int) -> list[Any]:
        return []

    async def my_style(self, chat_id: str) -> list[str]:
        return []


async def test_inbox_and_errands_get_read_memory_only_with_memory(
    db: aiosqlite.Connection,
) -> None:
    mem = Memory(UserDb(db, OWNER_ID), FakeDrive(), settings())
    inp = InboxInput("1", "Sam", "Sam", [SeriesItem("text", "hi")])
    cap = Capture()
    await InboxAgent(cap, NoReader(), settings(), lambda: NOW, mem).run(inp)
    assert "read_memory" in {t.name for t in cap.tools}
    cap = Capture()
    await InboxAgent(cap, NoReader(), settings(), lambda: NOW).run(inp)
    assert "read_memory" not in {t.name for t in cap.tools}

    async def busy(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
        return []

    cap = Capture()
    errands = ErrandsAgent(cap, NoReader(), busy, settings(), lambda: NOW, "", mem)
    await errands.run(ErrandInput("1", "Sam", "meet", "start"))
    memory_tool = next(t for t in cap.tools if t.name == "read_memory")
    assert memory_tool.kind == "read"
    assert not any(t.kind not in ("read", "propose") for t in cap.tools)


def test_google_callback_creates_the_folder(tmp_path: Path) -> None:  # F13-1: after connect
    google = Google(TOKEN_OK)
    app = create_app(cfg(tmp_path, mode="mock"), google_transport=google.transport)
    base = "http://localhost:8787"
    with TestClient(app, base_url=base, client=("127.0.0.1", 50000), follow_redirects=False) as c:
        origin = {"Origin": base}
        state = parse_qs(
            urlsplit(c.post("/google/start", headers=origin).headers["location"]).query
        )["state"][0]
        assert c.get("/google/callback", params={"code": "c", "state": state}).status_code == 302
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        for _ in range(50):
            if len(drive.files) == 7:
                break
            time.sleep(0.05)
        assert len(drive.files) == 7


async def test_people_only_the_current_correspondent_and_projects_by_trigger(
    db: aiosqlite.Connection,
) -> None:  # security: injected text must not pull notes about other people
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    ids = await mem.ensure()
    await drive.create_doc("Sam", ids["people"], "sam-note")
    await drive.create_doc("Alina", ids["people"], "alina-secret")
    await bind(db, drive, mem, "Sam", "1")
    await bind(db, drive, mem, "Alina", "2")
    await drive.create_doc("Atlas", ids["projects"], "atlas-note")

    async def tools(agent: Any, event: str = "start") -> list[Tool]:
        cap = Capture()
        if agent == "inbox":
            await InboxAgent(cap, NoReader(), settings(), lambda: NOW, mem).run(
                InboxInput("1", "Sam", "Sam", [SeriesItem("text", "hi")])
            )
        else:

            async def busy(a: datetime, b: datetime) -> list[tuple[datetime, datetime]]:
                return []

            await ErrandsAgent(cap, NoReader(), busy, settings(), lambda: NOW, "", mem).run(
                ErrandInput("1", "Sam", "meet", event)  # type: ignore[arg-type]
            )
        return [t for t in cap.tools if t.name == "read_memory"]

    (inbox,) = await tools("inbox")
    text = (await inbox.run({"section": "people"})).text
    assert text == "sam-note" and "alina" not in text
    (cmd,) = await tools("errands", "start")
    assert cmd.input_schema["properties"]["section"]["enum"] == ["people", "projects"]
    assert (await cmd.run({"section": "projects"})).text == "atlas-note"
    assert (await cmd.run({"section": "people"})).text == "sam-note"
    (reply,) = await tools("errands", "reply")
    assert reply.input_schema["properties"]["section"]["enum"] == ["people"]
    refused = await reply.run({"section": "projects"})
    assert "atlas" not in refused.text and "no access" in refused.text
    assert "never" in reply.description


async def test_file_search_looks_only_in_the_files_folder(  # security, F9
    db: aiosqlite.Connection,
) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    ids = await mem.ensure()
    for folder in (v for k, v in ids.items() if k != "files"):  # notes everywhere else
        await drive.create_doc("pitch notes", folder, "private")
    await drive.create_doc("pitch deck", "elsewhere", "public")  # not uploaded through Helmi
    assert await mem.find_file(["pitch"]) is None
    old, _ = await mem.add_file("pitch old.pdf", "application/pdf", b"1")
    new, link = await mem.add_file("pitch v3.pdf", "application/pdf", b"2")
    assert await mem.find_file(["nothing", "pitch"]) == ("pitch v3.pdf", link)  # newest first
    assert [i for i, _, _ in await mem.list_files()] == [new, old]
    drive.files[new]["trashed"] = True
    assert (await mem.find_file(["pitch"]))[0] == "pitch old.pdf"  # type: ignore[index]


async def test_an_existing_root_without_files_just_gets_the_folder(
    db: aiosqlite.Connection,
) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings("ru"))
    ids = await mem.ensure()
    await db.execute("DELETE FROM memory_nodes WHERE section='files'")
    await db.commit()
    before = dict(drive.files)
    again = await mem.ensure()
    assert {k: v for k, v in again.items() if k != "files"} == {
        k: v for k, v in ids.items() if k != "files"
    }
    assert [f["name"] for i, f in drive.files.items() if i not in before] == ["Файлы"]


async def test_a_hostile_mime_never_reaches_the_port(db: aiosqlite.Connection) -> None:
    drive = FakeDrive()
    mem = Memory(UserDb(db, OWNER_ID), drive, settings())
    fid, _ = await mem.add_file("a.bin", "x/y\r\nX-Evil: 1", b"abc")
    assert drive.files[fid]["mime"] == "application/octet-stream"
    assert "abc" not in repr(drive.calls)  # the record has a size, never the bytes
