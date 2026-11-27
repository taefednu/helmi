"""F27: what Helmi may read: four modes, the cutoff before everything, counters, «stop reading»."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast

import httpx
import pytest
from fastapi import Request

from nod.adapters.fake import FakeDrive
from nod.adapters.tg_client import Dialog, Folder, RecentMessage
from nod.chat_policy import ChatInfo
from nod.chat_rules import ChatRules, PrivacyRule
from nod.db import OWNER_ID, UserDb, open_db
from nod.gateway import Hub
from nod.memory import Memory
from nod.phone import require_phone
from nod.schemas import Item
from nod.settings import Settings
from tests.test_live import SECRET, msg
from tests.test_series import Series, frames_until
from tests.test_series import make_series as make_series  # fixture re-export

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
WORK, HELMI = Folder(5, "Work", frozenset({"7"})), Folder(6, "Helmi", frozenset({"8"}))


async def _as_owner(request: Request) -> None:
    request.state.hub = request.app.state.hub


def _login(s: Series) -> Callable[..., Any]:
    s.client.app.dependency_overrides[require_phone] = _as_owner  # type: ignore[attr-defined]
    s.tg.folder_list = [WORK, HELMI]
    s.tg.infos["8"] = ChatInfo("private", 8, 8, ("rustam",))
    return lambda fn, *a: s.client.portal.call(fn, *a)  # type: ignore[union-attr]


def _chat(n: int, msg_id: int = 0) -> dict[str, Any]:
    return {"chat": ChatInfo("private", n, n, ()), "chat_title": f"Chat{n}", "msg_id": msg_id or n}


def _read(s: Series, n: int) -> bool:
    """Does a message of chat ``n`` get as far as the AI's triage?"""
    before = len(s.triaged)
    s.deliver(msg(**_chat(n)))
    s.clock.t += 1000
    s.close()
    return len(s.triaged) > before


def _mode(s: Series, mode: str, rules: list[dict[str, Any]]) -> None:
    assert s.client.post("/m/api/privacy", json={"mode": mode, "rules": rules}).status_code == 204


def _folder_rule(f: Folder, effect: str) -> dict[str, Any]:
    return {"kind": "folder", "tg_id": f.id, "effect": effect, "title": f.title}


# tz: F27-1
def test_four_modes_and_a_change_applies_to_the_next_message(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    assert _read(s, 7) and _read(s, 8)  # as before F27: every private chat

    _mode(s, "all", [])
    assert _read(s, 7) and _read(s, 8)

    _mode(s, "all_except", [_folder_rule(WORK, "deny")])  # «everything except the folder Work»
    assert not _read(s, 7) and _read(s, 8)

    _mode(s, "only_selected", [_folder_rule(WORK, "allow")])
    assert _read(s, 7) and not _read(s, 8)

    _mode(s, "helmi_folder", [])  # only the folder named Helmi
    assert not _read(s, 7) and _read(s, 8)

    _mode(s, "all", [])  # and back: no restart in between
    assert _read(s, 7)
    assert s.client.get("/m/api/privacy").json() == {"mode": "all", "rules": []}


# tz: F27-1, INV-6
def test_deny_beats_every_mode_and_groups_need_an_allow(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    deny7 = {"kind": "chat", "tg_id": 7, "effect": "deny", "title": "Amal"}
    _mode(s, "all", [deny7])
    assert not _read(s, 7) and _read(s, 8)
    group = ChatInfo("group", 500, -500, ())

    async def to_me() -> str | None:  # a reply to the user's message: a group card (F28)
        return str(s.tg.owner_id)

    s.deliver(msg(chat=group, chat_title="Team", msg_id=1, sender_id="9", reply_sender_id=to_me))
    s.clock.t += 1000
    s.close()
    assert len(s.triaged) == 1  # the group is not read without an allow (only chat 8 was)
    allow = {"kind": "chat", "tg_id": -500, "effect": "allow", "title": "Team"}
    _mode(s, "all", [allow])
    s.deliver(msg(chat=group, chat_title="Team", msg_id=2, sender_id="9", reply_sender_id=to_me))
    s.clock.t += 1000
    s.close()
    assert [t.chat_id for t in s.triaged] == ["8", "-500"]


async def _dump(db: UserDb) -> dict[str, list[tuple[Any, ...]]]:
    out: dict[str, list[tuple[Any, ...]]] = {}
    async with db._conn.execute(  # pyright: ignore[reportPrivateUsage]
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ) as cur:
        names = [r[0] for r in await cur.fetchall()]
    for n in names:
        async with db._conn.execute(f"SELECT * FROM {n}") as cur:  # pyright: ignore[reportPrivateUsage]
            out[n] = [tuple(r) for r in await cur.fetchall()]
    return out


# tz: F27-2, INV-6 (CANARY)
def test_unallowed_chat_is_cut_off_before_the_ai_the_db_and_the_log(
    make_series: Callable[..., Series], caplog: pytest.LogCaptureFixture
) -> None:
    s = make_series()
    run = _login(s)
    _mode(s, "only_selected", [])  # chat 8 is a private chat the old policy would have read
    db = s.ingest.hub.db
    caplog.set_level(logging.DEBUG)
    before = run(_dump, db)
    caplog.clear()
    s.deliver(msg(**_chat(8), text="CANARY " + SECRET))
    s.clock.t += 1000
    s.close()
    assert s.triaged == [] and s.rt.users == []  # no AI call
    assert run(_dump, db) == before  # no row anywhere, not even a counter
    ours = [r for r in caplog.records if r.name.startswith("nod")]
    assert ours == [] and "CANARY" not in caplog.text  # nothing logged


# tz: F27-4
def test_counters_equal_incoming_events_and_hold_no_text(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    run = _login(s)
    _mode(s, "only_selected", [_folder_rule(WORK, "allow")])  # chat 7 only
    for i in range(3):
        s.deliver(msg(**_chat(7, 10 + i), text="CANARY " + SECRET))
    for i in range(2):
        s.deliver(msg(**_chat(8, 20 + i)))
    seen = s.client.get("/m/api/privacy/seen").json()
    assert seen["chats"] == [{"chat_id": "7", "title": "Chat7", "count": 3, "readable": True}]
    assert "open_texts" in seen
    assert "CANARY" not in str(run(_dump, s.ingest.hub.db))  # numbers and a title only
    # switched off: «not read · 0», and what was counted before is no longer shown as read
    _mode(s, "all_except", [{"kind": "chat", "tg_id": 7, "effect": "deny", "title": "Chat7"}])
    seen = s.client.get("/m/api/privacy/seen").json()
    assert seen["chats"] == [{"chat_id": "7", "title": "Chat7", "count": 0, "readable": False}]


async def _facts(hub: Hub) -> tuple[Memory, str, str, str]:
    """Memory on a fake Drive with three confirmed facts: two from chat 7, one from chat 8."""
    mem = Memory(hub.db, FakeDrive(), hub.settings, lambda: NOW)
    hub.memory = mem
    ids = [
        await mem.propose_fact("about", "Amal likes tea", "7", "Chat7"),
        await mem.propose_fact("people", "Amal is a doctor", "7", "Chat7"),
        await mem.propose_fact("about", "Rustam is late", "8", "Chat8"),
    ]
    for i in ids:
        assert i is not None and await mem.confirm_fact(i)
    return mem, ids[0] or "", ids[1] or "", ids[2] or ""


async def _drive_text(mem: Memory) -> str:
    drive = cast("FakeDrive", mem._drive)  # pyright: ignore[reportPrivateUsage]
    return "\n".join(str(f["text"]) for f in drive.files.values())


async def _fact_rows(hub: Hub) -> list[str]:
    async with hub.db.execute(
        "SELECT chat_id FROM memory_facts WHERE user_id=? ORDER BY chat_id", (hub.db.uid,)
    ) as cur:
        return [r["chat_id"] for r in await cur.fetchall()]


# tz: F27-5 (REST, the phone and the bot call the same Hub.stop_reading)
def test_stop_reading_rest_erases_facts_in_db_and_on_drive(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    run = _login(s)
    hub = s.ingest.hub
    s.tg.all_dialogs = [Dialog("7", "Chat7", "private", ("amal",))]
    mem, *_ = run(_facts, hub)
    s.seed_card("7")
    s.seed_card("8")
    assert "Amal likes tea" in run(_drive_text, mem) and run(_fact_rows, hub) == ["7", "7", "8"]

    assert s.client.post("/m/api/chats/7/stop-reading").status_code == 204

    text = run(_drive_text, mem)
    assert "Amal likes tea" not in text and "Amal is a doctor" not in text
    assert "Rustam is late" in text  # another chat's fact stays
    assert run(_fact_rows, hub) == ["8"]
    assert [c["actions"][0]["chat_id"] for c in s.queue()] == ["8"]  # the open card is gone
    priv = s.client.get("/m/api/privacy").json()
    assert {"kind": "chat", "tg_id": 7, "chat_id": "7", "effect": "deny", "title": "Chat7"} in (
        priv["rules"]
    )
    s.tg.infos["7"] = ChatInfo("private", 7, 7, ("amal",))
    assert not _read(s, 7)  # at once


# tz: F27-5 (the glasses: WS chat.stop_reading {card_id})
def test_stop_reading_from_the_glasses_over_ws(make_series: Callable[..., Series]) -> None:
    s = make_series()
    run = _login(s)
    hub = s.ingest.hub
    mem, *_ = run(_facts, hub)
    s.seed_card("7")
    (card,) = s.queue()
    with s.ws() as ws:
        ws.receive_json()
        ws.send_json({"type": "chat.stop_reading", "payload": {"card_id": card["id"]}})
        got = frames_until(ws, "privacy.changed")
        assert got[-1]["payload"] == {"mode": "all_except"}
    assert s.queue() == []
    assert "Amal likes tea" not in run(_drive_text, mem) and run(_fact_rows, hub) == ["8"]
    assert not _read(s, 7)
    rules = s.client.get("/m/api/privacy").json()["rules"]
    assert [(r["chat_id"], r["effect"]) for r in rules] == [("7", "deny")]


# tz: F27-5 (Drive down: the rule stands, the confirmed facts stay for a retry)
def test_stop_reading_keeps_confirmed_facts_when_drive_fails(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    run = _login(s)
    hub = s.ingest.hub
    mem, *_ = run(_facts, hub)

    async def down(_: str) -> str:
        raise httpx.ConnectError("drive is down")

    setattr(mem._drive, "read_doc", down)  # noqa: B010  # pyright: ignore[reportPrivateUsage]
    assert s.client.post("/m/api/chats/7/stop-reading").status_code == 502
    assert run(_fact_rows, hub) == ["7", "7", "8"]  # nothing lost, a retry finds them
    assert not _read(s, 7)  # still stopped


# tz: gate A tail
def test_erase_open_texts_also_drops_the_pending_card(make_series: Callable[..., Series]) -> None:
    s = make_series()
    run = _login(s)
    hub = s.ingest.hub
    s.seed_card("7")
    (card,) = s.queue()
    item = Item.model_validate({
        "id": "I1", "agent_id": "errands", "title": "Ask Amal", "line": "waiting", "was": "",
        "now": "", "state": "needs_you", "card_id": card["id"], "updated_at": NOW,
    })  # fmt: skip
    run(hub.item_put, item)
    assert s.client.post("/m/api/open-texts").json() == {"open": 0}
    assert s.queue() == []  # the card of the erased errand does not hang on


# tz: INV-10 (user B has his own rules and counters)
async def test_rules_and_counters_are_per_user() -> None:
    conn = await open_db(":memory:")
    await conn.execute("INSERT INTO users (id, ui_lang) VALUES ('u2', 'en')")
    await conn.commit()
    s = Settings(_env_file=None, db_path=":memory:")  # pyright: ignore[reportCallIssue]
    a = ChatRules(UserDb(conn, OWNER_ID), s)
    b = ChatRules(UserDb(conn, "u2"), s.model_copy(update={"chat_blocklist": []}))
    await a.seed()
    await b.seed()
    chat = ChatInfo("private", 7, 7, ())

    async def not_archived() -> bool:
        return False

    await a.set_privacy("only_selected", [PrivacyRule("chat", "9", "allow", "x")])
    await a.count("7", "Amal", "2026-11-27", "t")
    assert not await a.permits(chat, not_archived) and await b.permits(chat, not_archived)
    assert b.mode == "all_except" and await b.seen("2026-11-27") == []
    await a.set("7", "block", "Amal")
    assert await a.seen("2026-11-27") == [("7", "Amal", 0, False)]
    await conn.close()


# tz: F27-1, INV-6 — the catch-up after a pause reads only what the CURRENT rules allow
def test_catch_up_rereads_nothing_from_a_chat_the_new_mode_closed(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    s.tg.history["8"] = [RecentMessage("Rustam", "CANARY " + SECRET, False, 1)]
    s.ingest._missed = {"8": 1}  # pyright: ignore[reportPrivateUsage]
    s.ingest._span = {"8": (1, 1)}  # pyright: ignore[reportPrivateUsage]
    # while paused the user closed chat 8 through its Telegram folder
    _mode(s, "all_except", [_folder_rule(HELMI, "deny")])
    with s.ws() as ws:
        ws.receive_json()
        s.client.portal.call(s.ingest.catch_up, True)  # pyright: ignore[reportOptionalMemberAccess]
    assert s.triaged == [] and s.rt.users == []


# F30: the factory router is mounted on the real phone API (not only in its own unit app)
def test_factory_routes_are_mounted_on_the_phone_api(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    r = s.client.post("/m/api/agents/factory/start", json={"text": "отвечай клиентам про цены"})
    assert r.status_code != 404 and r.status_code != 405
