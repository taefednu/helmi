"""Card queue on SQLite: statuses, versions, TTL, idempotent decide.

Time always comes in as ``now`` (aware). The queue never calls the executor
and never writes outside the database.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import aiosqlite
from pydantic import TypeAdapter

from nod.db import UserDb
from nod.schemas import Action, Card, CardStatus, RecentResult

ACTIVE: tuple[CardStatus, ...] = ("thinking", "pending", "approved", "executing")
_ACTIONS = TypeAdapter(list[Action])
_COLS = (
    "id, version, status, created_at, pending_at, source, from_, gist, proposal, preview, actions,"
    " agent_id"
)

_SEL = f"{_COLS}, run_at"  # run_at (when the executor may start) is stored, not part of Card

DecideOutcome = Literal["unknown", "stale", "applied", "already", "expired"]


@dataclass(frozen=True)
class DecideResult:
    outcome: DecideOutcome
    card: Card | None  # None only for "unknown"; for "stale" it is the current card


def _ts(dt: datetime | None) -> str | None:
    # UTC ISO strings sort lexicographically in time order
    return None if dt is None else dt.astimezone(UTC).isoformat()


def _row_to_card(row: aiosqlite.Row, now: datetime | None = None) -> Card:
    d: dict[str, Any] = dict(row)
    d["from"] = d.pop("from_")
    run_at = d.pop("run_at")
    if now is not None and d["status"] == "approved" and run_at is not None:
        # time left in the undo window, as of this read (the client counts down from it)
        left = datetime.fromisoformat(run_at) - now
        d["undo_ms"] = max(0, int(left.total_seconds() * 1000))
    d["actions"] = _ACTIONS.validate_python(json.loads(d["actions"]))
    return Card.model_validate(d)


class Queue:
    def __init__(self, db: UserDb, ttl_minutes: int) -> None:
        self._db = db
        self._ttl = timedelta(minutes=ttl_minutes)
        self.clock: Callable[[], datetime] | None = None  # the Hub sets it: undo_ms needs "now"

    def _card(self, row: aiosqlite.Row) -> Card:
        return _row_to_card(row, self.clock() if self.clock else None)

    # ── reads ────────────────────────────────────────────────────────────
    async def _raw(self, card_id: str) -> Card | None:
        async with self._db.execute(
            f"SELECT {_SEL} FROM cards WHERE user_id=? AND id=?", (self._db.uid, card_id)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else self._card(row)

    async def _positions(self) -> tuple[list[Card], int]:
        marks = ",".join("?" * len(ACTIVE))
        sql = (
            f"SELECT {_SEL} FROM cards WHERE user_id=? AND status IN ({marks}) "
            "ORDER BY created_at, id"
        )
        async with self._db.execute(sql, (self._db.uid, *ACTIVE)) as cur:
            cards = [self._card(r) for r in await cur.fetchall()]
        total = len(cards)
        for i, c in enumerate(cards, 1):
            c.queue_pos, c.queue_total = i, total
        return cards, total

    async def get(self, card_id: str) -> Card | None:
        card = await self._raw(card_id)
        if card is None or card.status not in ACTIVE:
            return card
        for c in (await self._positions())[0]:
            if c.id == card_id:
                return c
        return card

    async def active(self) -> list[Card]:
        return (await self._positions())[0]

    # ── writes ───────────────────────────────────────────────────────────
    async def create(self, card: Card, now: datetime) -> Card:
        if card.status not in ("thinking", "pending"):
            raise ValueError(f"cannot create card in status {card.status}")
        card = card.model_copy(
            update={
                "version": 1,
                "queue_pos": None,
                "queue_total": None,
                "pending_at": now if card.status == "pending" else None,
            }
        )
        await self._db.execute(
            f"INSERT INTO cards (user_id, {_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self._db.uid, card.id, card.version, card.status, _ts(card.created_at),
                _ts(card.pending_at),
                card.source, card.from_, card.gist, card.proposal, card.preview,
                _ACTIONS.dump_json(card.actions).decode(), card.agent_id,
            ),
        )  # fmt: skip
        await self._db.commit()
        return await self._need(card.id)

    async def _need(self, card_id: str) -> Card:
        card = await self.get(card_id)
        assert card is not None
        return card

    async def _change(
        self,
        card_id: str,
        from_: tuple[CardStatus, ...],
        sets: dict[str, Any],
        bump: bool,
    ) -> Card | None:
        """Atomic UPDATE guarded by current status; None if card is missing or in another status."""
        cols = ", ".join(f"{k}=?" for k in sets)
        if bump:
            cols = f"{cols}, version=version+1" if cols else "version=version+1"
        marks = ",".join("?" * len(from_))
        cur = await self._db.execute(
            f"UPDATE cards SET {cols} WHERE user_id=? AND id=? AND status IN ({marks})",
            (*sets.values(), self._db.uid, card_id, *from_),
        )
        await self._db.commit()
        return await self._need(card_id) if cur.rowcount == 1 else None

    async def update_content(
        self,
        card_id: str,
        *,
        gist: str | None = None,
        proposal: str | None = None,
        preview: str | None = None,
        actions: list[Action] | None = None,
    ) -> Card | None:
        """Replace content of a thinking/pending card; version+1 only if something changed."""
        cur = await self._raw(card_id)
        if cur is None or cur.status not in ("thinking", "pending"):
            return None
        new = cur.model_copy(
            update={
                k: v
                for k, v in (("gist", gist), ("proposal", proposal), ("preview", preview),
                             ("actions", actions))
                if v is not None
            }
        )  # fmt: skip
        Card.model_validate(new.model_dump(by_alias=True))  # budgets
        sets = self._content_sets(cur, new)
        if not sets:
            return await self._need(card_id)
        return await self._change(card_id, ("thinking", "pending"), sets, bump=True)

    @staticmethod
    def _content_sets(old: Card, new: Card) -> dict[str, Any]:
        sets: dict[str, Any] = {
            k: getattr(new, k)
            for k in ("gist", "proposal", "preview")
            if getattr(new, k) != getattr(old, k)
        }
        if new.actions != old.actions:
            sets["actions"] = _ACTIONS.dump_json(new.actions).decode()
        return sets

    async def set_pending(
        self,
        card_id: str,
        now: datetime,
        *,
        gist: str | None = None,
        proposal: str | None = None,
        preview: str | None = None,
        actions: list[Action] | None = None,
    ) -> Card | None:
        """thinking -> pending (after agent or voice edit): optional content, version+1 once."""
        cur = await self._raw(card_id)
        if cur is None or cur.status != "thinking":
            return None
        new = cur.model_copy(
            update={
                k: v
                for k, v in (("gist", gist), ("proposal", proposal), ("preview", preview),
                             ("actions", actions))
                if v is not None
            }
        )  # fmt: skip
        Card.model_validate(new.model_dump(by_alias=True))
        sets = self._content_sets(cur, new) | {"status": "pending", "pending_at": _ts(now)}
        return await self._change(card_id, ("thinking",), sets, bump=True)

    async def begin_edit(self, card_id: str, version: int | None = None) -> Card | None:
        """pending -> thinking (audio.start edit), version+1. ``version``: only if it is still
        this one (the card was not updated since the caller looked at it)."""
        if version is not None:
            cur = await self._db.execute(
                "UPDATE cards SET status='thinking', version=version+1 "
                "WHERE user_id=? AND id=? AND status='pending' AND version=?",
                (self._db.uid, card_id, version),
            )
            await self._db.commit()
            return await self._need(card_id) if cur.rowcount == 1 else None
        return await self._change(card_id, ("pending",), {"status": "thinking"}, bump=True)

    async def cancel_edit(self, card_id: str, now: datetime) -> Card | None:
        """thinking -> pending without text change, version+1, TTL restarts."""
        return await self._change(
            card_id, ("thinking",), {"status": "pending", "pending_at": _ts(now)}, bump=True
        )

    async def mark_executing(self, card_id: str, now: datetime) -> Card | None:
        """approved -> executing: the claim before the executor. Only after the undo window
        (``run_at``), so a stale timer can never send early."""
        cur = await self._db.execute(
            "UPDATE cards SET status='executing' "
            "WHERE user_id=? AND id=? AND status='approved' AND (run_at IS NULL OR run_at<=?)",
            (self._db.uid, card_id, _ts(now)),
        )
        await self._db.commit()
        return await self._need(card_id) if cur.rowcount == 1 else None

    async def due(self, now: datetime) -> list[str]:
        """ids of approved cards whose undo window is over."""
        sql = (
            "SELECT id FROM cards WHERE user_id=? AND status='approved' "
            "AND (run_at IS NULL OR run_at<=?)"
        )
        async with self._db.execute(sql, (self._db.uid, _ts(now))) as cur:
            return [r["id"] for r in await cur.fetchall()]

    async def undo(self, card_id: str, version: int, now: datetime) -> DecideResult:
        """approved -> pending inside the window: version+1, TTL restarts. After the window
        (or if the executor already has it) the outcome is "already"."""
        card = await self.get(card_id)
        if card is None:
            return DecideResult("unknown", None)
        if card.version != version:
            return DecideResult("stale", card)
        cur = await self._db.execute(
            "UPDATE cards SET status='pending', pending_at=?, run_at=NULL, version=version+1 "
            "WHERE user_id=? AND id=? AND status='approved' AND version=? AND run_at>?",
            (_ts(now), self._db.uid, card_id, version, _ts(now)),
        )
        await self._db.commit()
        fresh = await self._need(card_id)
        if cur.rowcount == 1:
            return DecideResult("applied", fresh)
        return DecideResult("stale" if fresh.version != version else "already", fresh)

    async def mark_done(self, card_id: str, now: datetime, summary: list[str]) -> Card | None:
        sets = {"status": "done", "finished_at": _ts(now), "summary": json.dumps(summary)}
        return await self._change(card_id, ("executing",), sets, bump=False)

    async def mark_failed(
        self, card_id: str, now: datetime, error: str, retry: bool = False
    ) -> Card | None:
        sets = {
            "status": "failed", "finished_at": _ts(now), "error": error,
            "retry": "1" if retry else None,
        }  # fmt: skip
        return await self._change(card_id, ("executing",), sets, bump=False)

    async def retry(
        self, card_id: str, version: int, now: datetime, run_at: datetime
    ) -> DecideResult:
        """failed + retryable -> approved through a new undo window, version+1: the same text
        goes again. One winner: the UPDATE is guarded by status and version."""
        card = await self.get(card_id)
        if card is None:
            return DecideResult("unknown", None)
        if card.version != version:
            return DecideResult("stale", card)
        cur = await self._db.execute(
            "UPDATE cards SET status='approved', run_at=?, finished_at=NULL, error=NULL, "
            "retry=NULL, version=version+1 WHERE user_id=? AND id=? AND status='failed' "
            "AND retry='1' AND version=?",
            (_ts(run_at), self._db.uid, card_id, version),
        )
        await self._db.commit()
        fresh = await self._need(card_id)
        if cur.rowcount == 1:
            return DecideResult("applied", fresh)
        return DecideResult("stale" if fresh.version != version else "already", fresh)

    async def recent(self, now: datetime, minutes: int) -> list[RecentResult]:
        """done/failed cards finished within ``minutes`` (for hello after a reconnect)."""
        sql = (
            "SELECT id, status, summary, error, version, retry FROM cards "
            "WHERE user_id=? AND status IN ('done','failed') AND finished_at >= ? "
            "ORDER BY finished_at, id"
        )
        since = _ts(now - timedelta(minutes=minutes))
        async with self._db.execute(sql, (self._db.uid, since)) as cur:
            rows = await cur.fetchall()
        return [
            RecentResult(
                card_id=r["id"],
                ok=r["status"] == "done",
                summary=json.loads(r["summary"] or "[]"),
                error=r["error"] or "",
                version=r["version"],
                retry=True if r["status"] == "failed" and r["retry"] == "1" else None,
            )
            for r in rows
        ]

    async def recover(self, now: datetime) -> tuple[int, list[str]]:
        """After a restart: executing -> failed (a send is not idempotent, never retry);
        approved (still in the undo window, nothing was sent) -> pending; thinking with content
        (a voice edit) -> pending; empty thinking -> failed. Returns the count and the ids
        of the cards that were executing (their items need to hear it)."""
        t, n, uid = _ts(now), 0, self._db.uid
        async with self._db.execute(
            "SELECT id FROM cards WHERE user_id=? AND status='executing'", (self._db.uid,)
        ) as cur:
            lost = [r["id"] for r in await cur.fetchall()]
        for sql, args in (
            (
                "UPDATE cards SET status='failed', finished_at=?, error='Unknown result' "
                "WHERE user_id=? AND status='executing'",
                (t, uid),
            ),
            (
                "UPDATE cards SET status='pending', pending_at=?, run_at=NULL, version=version+1 "
                "WHERE user_id=? AND status='approved'",
                (t, uid),
            ),
            (
                "UPDATE cards SET status='pending', pending_at=?, version=version+1 "
                "WHERE user_id=? AND status='thinking' AND proposal<>''",
                (t, uid),
            ),
            (
                "UPDATE cards SET status='failed', finished_at=?, error='Interrupted' "
                "WHERE user_id=? AND status='thinking'",
                (t, uid),
            ),
        ):
            n += (await self._db.execute(sql, args)).rowcount
        await self._db.commit()
        return n, lost

    def _is_due(self, card: Card, now: datetime) -> bool:
        return card.pending_at is not None and card.pending_at + self._ttl <= now

    async def _expire(self, card_id: str) -> Card | None:
        return await self._change(card_id, ("pending",), {"status": "expired"}, bump=False)

    async def decide(
        self,
        card_id: str,
        decision: Literal["approve", "skip"],
        version: int,
        now: datetime,
        run_at: datetime | None = None,
    ) -> DecideResult:
        """``run_at``: for approve, the moment the executor may start (end of the undo window)."""
        card = await self.get(card_id)
        if card is None:
            return DecideResult("unknown", None)
        if card.version != version:
            return DecideResult("stale", card)
        if card.status != "pending":
            return DecideResult("already", card)
        if self._is_due(card, now):
            await self._expire(card_id)  # None on a lost race: re-read either way
            return DecideResult("expired", await self._need(card_id))
        target = "approved" if decision == "approve" else "skipped"
        cur = await self._db.execute(
            "UPDATE cards SET status=?, run_at=? "
            "WHERE user_id=? AND id=? AND status='pending' AND version=?",
            (target, _ts(run_at), self._db.uid, card_id, version),
        )
        await self._db.commit()
        applied = cur.rowcount == 1
        # on a lost race the card is re-read and classified as "already" (or "stale")
        fresh = await self._need(card_id)
        if applied:
            return DecideResult("applied", fresh)
        return DecideResult("stale" if fresh.version != version else "already", fresh)

    async def expire_due(self, now: datetime) -> list[Card]:
        async with self._db.execute(
            f"SELECT {_SEL} FROM cards WHERE user_id=? AND status='pending'", (self._db.uid,)
        ) as cur:
            due = [self._card(r) for r in await cur.fetchall()]
        out: list[Card] = []
        for c in due:
            if self._is_due(c, now) and (changed := await self._expire(c.id)) is not None:
                out.append(changed)
        return out

    async def clear(self) -> list[Card]:
        """queue.clear: pending -> skipped. Contract is silent; other statuses are untouched."""
        async with self._db.execute(
            "SELECT id FROM cards WHERE user_id=? AND status='pending'", (self._db.uid,)
        ) as cur:
            ids = [r["id"] for r in await cur.fetchall()]
        out: list[Card] = []
        for i in ids:
            if c := await self._change(i, ("pending",), {"status": "skipped"}, bump=False):
                out.append(c)
        return out
