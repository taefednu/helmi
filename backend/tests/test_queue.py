import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite
import pytest

from nod.db import SCHEMA, open_db
from nod.queue import Queue
from nod.schemas import Card, TgSendMessage

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
TTL = 120


def mk(cid: str, status: str = "pending", minutes: int = 0) -> Card:
    return Card.model_validate(
        {
            "id": cid, "version": 7, "status": status,
            "created_at": T0 + timedelta(minutes=minutes),
            "source": "incoming", "from": "Amal", "gist": "g", "proposal": "p", "preview": "v",
            "actions": [],
        }
    )  # fmt: skip


def act(text: str) -> TgSendMessage:
    return TgSendMessage(kind="tg.send_message", chat_id="1", chat_title="Amal", text=text)


@pytest.fixture
async def q() -> AsyncIterator[Queue]:
    db = await open_db(":memory:")
    yield Queue(db, TTL)
    await db.close()


async def test_create_pending_sets_pending_at_and_version(q: Queue) -> None:
    c = await q.create(mk("a"), T0)
    assert (c.version, c.pending_at, c.queue_pos, c.queue_total) == (1, T0, 1, 1)
    t = await q.create(mk("b", "thinking", 1), T0)
    assert t.pending_at is None and t.version == 1 and (t.queue_pos, t.queue_total) == (2, 2)


async def test_get_unknown_and_actions_roundtrip(q: Queue) -> None:
    assert await q.get("nope") is None
    c = mk("a").model_copy(update={"actions": [act("hi")]})
    got = await q.create(c, T0)
    assert got.actions == [act("hi")]


async def test_decide_unknown(q: Queue) -> None:
    r = await q.decide("nope", "approve", 1, T0)
    assert (r.outcome, r.card) == ("unknown", None)


async def test_decide_stale_returns_current_card_and_changes_nothing(q: Queue) -> None:
    await q.create(mk("a"), T0)
    r = await q.decide("a", "approve", 2, T0)
    assert r.outcome == "stale" and r.card is not None and r.card.version == 1
    assert r.card.status == "pending"


async def test_decide_applied_approve_and_skip_keep_version(q: Queue) -> None:
    await q.create(mk("a"), T0)
    await q.create(mk("b", minutes=1), T0)
    ra = await q.decide("a", "approve", 1, T0)
    rb = await q.decide("b", "skip", 1, T0)
    assert ra.outcome == rb.outcome == "applied"
    assert ra.card is not None and (ra.card.status, ra.card.version) == ("approved", 1)
    assert rb.card is not None and (rb.card.status, rb.card.version) == ("skipped", 1)


async def test_decide_already_on_repeat(q: Queue) -> None:
    await q.create(mk("a"), T0)
    await q.decide("a", "approve", 1, T0)
    r = await q.decide("a", "approve", 1, T0)
    assert r.outcome == "already" and r.card is not None and r.card.status == "approved"


async def test_concurrent_approve_exactly_one_applied(q: Queue) -> None:
    await q.create(mk("a"), T0)
    rs = await asyncio.gather(*(q.decide("a", "approve", 1, T0) for _ in range(5)))
    assert sorted(r.outcome for r in rs) == ["already"] * 4 + ["applied"]


async def test_decide_on_expired_card_does_not_approve(q: Queue) -> None:
    await q.create(mk("a"), T0)
    r = await q.decide("a", "approve", 1, T0 + timedelta(minutes=TTL))
    assert r.outcome == "expired" and r.card is not None and r.card.status == "expired"
    assert (await q.decide("a", "approve", 1, T0)).outcome == "already"


async def test_version_rules(q: Queue) -> None:
    await q.create(mk("a"), T0)
    c = await q.update_content("a", gist="new")
    assert c is not None and c.version == 2 and c.gist == "new"
    c = await q.update_content("a", gist="new")  # no change
    assert c is not None and c.version == 2
    c = await q.update_content("a", actions=[act("x")])
    assert c is not None and c.version == 3
    c = await q.begin_edit("a")
    assert c is not None and (c.status, c.version) == ("thinking", 4)
    c = await q.cancel_edit("a", T0)
    assert c is not None and (c.status, c.version, c.gist) == ("pending", 5, "new")
    await q.begin_edit("a")
    c = await q.set_pending("a", T0, preview="edited", proposal="Send")
    assert c is not None and (c.status, c.version, c.preview) == ("pending", 7, "edited")


async def test_transitions_guard_status(q: Queue) -> None:
    await q.create(mk("a"), T0)
    assert await q.mark_executing("a", T0) is None  # pending, not approved
    assert await q.cancel_edit("a", T0) is None
    await q.decide("a", "approve", 1, T0)
    ex = await q.mark_executing("a", T0)
    assert ex is not None and ex.status == "executing"
    done = await q.mark_done("a", T0, [])
    assert done is not None and (done.status, done.version, done.queue_pos) == ("done", 1, None)


async def test_mark_failed(q: Queue) -> None:
    await q.create(mk("a"), T0)
    await q.decide("a", "approve", 1, T0)
    await q.mark_executing("a", T0)
    f = await q.mark_failed("a", T0, "x")
    assert f is not None and f.status == "failed"


async def test_expire_due_boundary(q: Queue) -> None:
    await q.create(mk("a"), T0)
    assert await q.expire_due(T0 + timedelta(minutes=TTL, seconds=-1)) == []
    out = await q.expire_due(T0 + timedelta(minutes=TTL))
    assert [(c.id, c.status) for c in out] == [("a", "expired")]
    assert await q.expire_due(T0 + timedelta(days=1)) == []


async def test_expire_skips_thinking_and_approved(q: Queue) -> None:
    await q.create(mk("t", "thinking"), T0)
    await q.create(mk("p", minutes=1), T0)
    await q.decide("p", "approve", 1, T0)
    assert await q.expire_due(T0 + timedelta(days=1)) == []


async def test_active_filters_and_orders_with_positions(q: Queue) -> None:
    for i, cid in enumerate(["c", "a", "b", "d", "e"]):
        await q.create(mk(cid, minutes=i), T0)
    await q.decide("a", "skip", 1, T0)  # skipped
    await q.decide("b", "approve", 1, T0)
    await q.mark_executing("b", T0)
    await q.mark_done("b", T0, [])  # done
    await q.decide("d", "approve", 1, T0)  # approved: still active
    out = await q.active()
    got = [(c.id, c.queue_pos, c.queue_total) for c in out]
    assert got == [("c", 1, 3), ("d", 2, 3), ("e", 3, 3)]
    await q.expire_due(T0 + timedelta(days=1))  # c and e expire
    assert [c.id for c in await q.active()] == ["d"]


async def test_clear_skips_pending_only(q: Queue) -> None:
    await q.create(mk("p"), T0)
    await q.create(mk("t", "thinking", 1), T0)
    await q.create(mk("x", minutes=2), T0)
    await q.decide("x", "approve", 1, T0)
    out = await q.clear()
    assert [(c.id, c.status) for c in out] == [("p", "skipped")]
    assert [c.id for c in await q.active()] == ["t", "x"]


async def test_recent_window_and_payload(q: Queue) -> None:
    for cid in "abc":
        await q.create(mk(cid), T0)
        await q.decide(cid, "approve", 1, T0)
        await q.mark_executing(cid, T0)
    await q.mark_done("a", T0, ["Sent to Amal"])
    await q.mark_failed("b", T0 + timedelta(minutes=5), "Send failed")
    await q.mark_done("c", T0 - timedelta(minutes=30), ["old"])  # outside the window
    got = await q.recent(T0 + timedelta(minutes=9), 10)
    assert [(r.card_id, r.ok, r.summary, r.error) for r in got] == [
        ("a", True, ["Sent to Amal"], ""),
        ("b", False, [], "Send failed"),
    ]
    assert [r.card_id for r in await q.recent(T0 + timedelta(minutes=11), 10)] == ["b"]


async def test_open_db_adds_late_columns_to_old_database(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    old = await aiosqlite.connect(path)
    late_cards = ",\n    finished_at TEXT,\n    summary     TEXT,\n    error       TEXT"
    old_schema = SCHEMA.replace(late_cards, "")
    await old.executescript(old_schema.replace(",\n    client      TEXT", ""))
    await old.commit()
    await old.close()
    db = await open_db(path)
    cols: set[str] = set()
    for table in ("cards", "pairs"):
        async with db.execute(f"PRAGMA table_info({table})") as cur:
            cols |= {r["name"] for r in await cur.fetchall()}
    await db.close()
    assert {"run_at", "finished_at", "summary", "error", "client"} <= cols


async def test_recover_after_restart(q: Queue) -> None:
    for cid in ("ap", "ex", "ed"):
        await q.create(mk(cid), T0)
    await q.decide("ap", "approve", 1, T0)  # approved
    await q.decide("ex", "approve", 1, T0)
    await q.mark_executing("ex", T0)
    await q.begin_edit("ed")  # a voice edit in flight, content kept
    await q.create(mk("em", "thinking").model_copy(update={"proposal": ""}), T0)
    later = T0 + timedelta(hours=1)
    assert (await q.recover(later))[0] == 4
    got = {c.id: await q.get(c.id) for c in [mk(i) for i in ("ap", "ex", "ed", "em")]}
    assert [(c.status, c.version) for c in got.values() if c] == [
        ("pending", 2), ("failed", 1), ("pending", 3), ("failed", 1),
    ]  # fmt: skip
    ed = got["ed"]
    assert ed is not None and ed.pending_at == later
    assert [(r.card_id, r.error) for r in await q.recent(later, 10)] == [
        ("em", "Interrupted"), ("ex", "Unknown result"),
    ]  # fmt: skip
    assert (await q.recover(later))[0] == 0


async def test_decide_expired_returns_fresh_card_on_lost_race(
    q: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    await q.create(mk("a"), T0)
    real = q._expire  # pyright: ignore[reportPrivateUsage]

    async def lost(card_id: str) -> Card | None:
        await real(card_id)  # another task expired it first: our own UPDATE reports None
        return None

    monkeypatch.setattr(q, "_expire", lost)
    r = await q.decide("a", "approve", 1, T0 + timedelta(minutes=TTL))
    assert r.outcome == "expired" and r.card is not None and r.card.status == "expired"
