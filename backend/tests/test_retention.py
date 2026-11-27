# ruff: noqa: RUF001  # Cyrillic is the point of the language check
"""INV-5 (26.11): texts of cards, receipts, errands and promises are deleted after 48 h."""

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from nod.gateway import Hub
from nod.items import ItemStore, ReceiptStore
from nod.promises import Promise, PromiseStore
from nod.schemas import Item, Receipt
from tests.test_gateway import Env
from tests.test_gateway import make_env as make_env  # fixture re-export
from tests.test_phone import Clock, issue, make

CANARY = "CANARY-9c41"


async def _dump(e: Env) -> str:
    db, out = e.hub.db._conn, list[str]()  # pyright: ignore[reportPrivateUsage]
    async with db.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
        names = [r["name"] for r in await cur.fetchall()]
    for n in names:
        async with db.execute(f"SELECT * FROM {n}") as cur:
            out += [str(tuple(r)) for r in await cur.fetchall()]
    return "\n".join(out)


def test_texts_deleted_after_48_hours(make_env: Callable[..., Env]) -> None:
    e = make_env()
    hub = e.hub

    async def seed() -> None:
        card = await e.add()  # a finished card with the canary in every text column
        await hub.db.execute(
            "UPDATE cards SET status='done', finished_at=?, gist=?, preview=?, actions=?, "
            "summary=? WHERE user_id=? AND id=?",
            (e.clock().isoformat(), CANARY, CANARY, f'["{CANARY}"]', CANARY, hub.db.uid, card.id),
        )
        await ReceiptStore(hub.db).add(
            Receipt(id="r1", card_id=card.id, kind="tg.message", target="Amal",
                    at=e.clock(), text=CANARY, ref="1")
        )  # fmt: skip
        await ItemStore(hub.db).upsert(
            Item(id="i1", agent_id="errands", title="t", line="l", state="done", was=CANARY,
                 now=CANARY, updated_at=e.clock())
        )  # fmt: skip
        await hub.db.execute(
            "INSERT INTO promises (user_id, id, direction, chat_id, counterpart, what, keywords, "
            "due_at, state, source_msg_id) "
            "VALUES (?, 'p1','mine','7','Amal',?, '[]', ?, 'done', 1)",
            (hub.db.uid, CANARY, e.clock().isoformat()),
        )
        await hub.db.commit()

    e.call(seed)
    e.clock.t += timedelta(hours=47)
    e.call(hub.expire_once)
    assert CANARY in e.call(lambda: _dump(e))
    e.clock.t += timedelta(hours=2)
    e.call(hub.expire_once)
    assert CANARY not in e.call(lambda: _dump(e))


# ── 27.11: an open errand or promise keeps its text at most 14 days, then Erase ──────────────────


async def _seed_open(hub: Hub, now: datetime) -> None:
    """An open errand (with its errands row) and an open promise, both carrying the canary."""
    await ItemStore(hub.db).upsert(
        Item(id="i1", agent_id="errands", title="t", line="l", state="waiting", was=CANARY,
             now=CANARY, updated_at=now)
    )  # fmt: skip
    await hub.db.execute(
        "INSERT INTO errands (user_id, item_id, chat_id, chat_title, goal, waiting_since) "
        "VALUES (?, 'i1','7','Amal',?,?)", (hub.db.uid, CANARY, now.isoformat())
    )  # fmt: skip
    await PromiseStore(hub.db).add(
        Promise("p1", "mine", "7", "Amal", CANARY, [], now + timedelta(days=3), "open", 1,
                born_at=now)
    )  # fmt: skip
    await hub.db.commit()


def test_open_text_closed_after_14_days_then_gone(make_env: Callable[..., Env]) -> None:
    e = make_env()
    hub = e.hub
    e.call(lambda: _seed_open(hub, e.clock()))
    e.clock.t += timedelta(days=13)
    e.call(hub.expire_once)
    assert CANARY in e.call(lambda: _dump(e))
    assert e.call(hub.open_text_count) == 2
    e.clock.t += timedelta(days=2)
    e.call(hub.expire_once)  # 15 days: closed, the text waits for the 48 h purge
    assert e.call(hub.open_text_count) == 0
    assert CANARY in e.call(lambda: _dump(e))
    e.clock.t += timedelta(hours=49)
    e.call(hub.expire_once)
    assert CANARY not in e.call(lambda: _dump(e))


def test_erase_closes_and_deletes_now_and_tells_the_glasses(tmp_path: Path) -> None:
    clock = Clock()
    with make(tmp_path, clock) as c:
        hub = cast(Hub, c.app.state.hub)  # type: ignore[attr-defined]  # pyright: ignore
        c.get(f"/m?k={issue(c)}")
        sent = list[tuple[str, dict[str, Any]]]()
        real = hub._send_all  # pyright: ignore[reportPrivateUsage]

        async def spy(type_: str, payload: dict[str, Any]) -> None:
            sent.append((type_, payload))
            await real(type_, payload)

        hub._send_all = spy  # type: ignore[method-assign] # pyright: ignore[reportPrivateUsage]
        c.portal.call(lambda: _seed_open(hub, clock()))  # pyright: ignore[reportOptionalMemberAccess]
        assert c.get("/m/api/open-texts").json() == {"open": 2}
        assert c.post("/m/api/open-texts").json() == {"open": 0}
        assert [p["state"] for t, p in sent if t == "item.upsert"] == ["done"]
        assert any(t == "agents" for t, _ in sent)  # the tiles were recomputed
        db = sqlite3.connect(tmp_path / "nod.sqlite")
        assert CANARY not in "".join(str(r) for t in ("items", "errands", "promises")
                                     for r in db.execute(f"SELECT * FROM {t}"))  # fmt: skip


@pytest.mark.parametrize("lang,word", [("en", "Open errands and promises with text: 2"),
                                       ("ru", "Открытых дел с текстом: 2")])  # fmt: skip
def test_privacy_page_shows_the_open_count(tmp_path: Path, lang: str, word: str) -> None:
    with make(tmp_path, ui_lang=lang) as c:
        hub = cast(Hub, c.app.state.hub)  # type: ignore[attr-defined]  # pyright: ignore
        c.get(f"/m?k={issue(c)}")
        c.portal.call(lambda: _seed_open(hub, hub.now()))  # pyright: ignore[reportOptionalMemberAccess]
        assert word in c.get("/m/privacy").text


# tz: INV-5, F28
async def test_group_digests_and_their_notes_live_48_hours_in_any_timezone() -> None:
    from datetime import UTC, timedelta, timezone

    from nod.db import OWNER_ID, UserDb, open_db, purge_texts

    conn = await open_db(":memory:")
    db = UserDb(conn, OWNER_ID)
    tz = timezone(timedelta(hours=5))
    now = datetime(2026, 11, 27, 12, tzinfo=tz)
    for id_, age in (("old", 49), ("new", 47)):
        at = (now - timedelta(hours=age)).astimezone(UTC).isoformat()
        await db.execute(
            "INSERT INTO group_digests (user_id, id, chat_id, period_start, summary, mentions) "
            "VALUES (?, ?, '-1', ?, 's', 0)", (db.uid, id_, at),
        )  # fmt: skip
        await db.execute(
            "INSERT INTO items (user_id, id, agent_id, title, line, state, was, now, updated_at) "
            "VALUES (?, ?, 'inbox', 't', 'l', 'needs_you', '', '', ?)",
            (db.uid, f"gd-{id_}", at),
        )
    await db.commit()
    await purge_texts(db, now - timedelta(hours=48))
    async with db.execute("SELECT id FROM group_digests WHERE user_id=?", (db.uid,)) as cur:
        assert [r["id"] for r in await cur.fetchall()] == ["new"]
    async with db.execute("SELECT id FROM items WHERE user_id=?", (db.uid,)) as cur:
        assert [r["id"] for r in await cur.fetchall()] == ["gd-new"]
