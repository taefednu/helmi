# ruff: noqa: RUF001  # Cyrillic phrases for the ru interface
"""F23: one agent hands a task to another (Inbox -> Errands -> Calendar -> Promises).

A handoff is internal bookkeeping, not a write to the outside world: it asks no tap and calls no
adapter. Everything that leaves (a message, an event) is still a card the user approves, run only
by the executor (INV-1). The journal holds ids and a reason code, never a text (INV-5). A chain
is at most ``MAX_DEPTH`` handoffs and never returns to an agent it has already passed (F23-2).
"""

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import aiosqlite
from pydantic import BaseModel
from ulid import ULID

from nod import display
from nod.db import UserDb
from nod.schemas import ITEM_LINE_MAX, Item

if TYPE_CHECKING:
    from nod.gateway import Hub

log = logging.getLogger(__name__)

MAX_DEPTH = 3  # handoffs in one chain, so at most four agents
CALENDAR, PROMISES = "calendar", "promises"
# These two take part in a chain but own no items: the item stays with the agent that holds it.
PSEUDO = (CALENDAR, PROMISES)
REASONS = ("multistep", "scope", "calendar", "promise")

# name, dative (ru), verb (ru) of the base agents; a custom agent is named from the book.
_T: dict[str, dict[str, object]] = {
    "en": {
        "names": {
            "inbox": ("Inbox", "Inbox", "handed"),
            "errands": ("Errands", "Errands", "handed"),
            CALENDAR: ("Calendar", "Calendar", "handed"),
            PROMISES: ("Promises", "Promises", "handed"),
        },
        "line": "{a} {v} the task to {b}",
        "to_custom": "{n}",
        "custom_verb": "handed",
        # what a step did, by the reason it passed the task on
        "did": {
            "multistep": "Passed on a multi-step task",
            "scope": "Passed it on by topic",
            "calendar": "Checked the calendar",
            "promise": "Event agreed, promise noted",
        },
        "last": {
            "needs_you": "Waits for you",
            "working": "Working on it",
            "waiting": "Waits for the answer",
            "done": "Done",
            "failed": "Failed",
        },
        "noted": "Promise noted",
    },
    "ru": {
        "names": {
            "inbox": ("Входящие", "Входящим", "передали"),
            "errands": ("Поручения", "Поручениям", "передали"),
            CALENDAR: ("Календарь", "Календарю", "передал"),
            PROMISES: ("Обещания", "Обещаниям", "передали"),
        },
        "line": "{a} {v} дело {b}",
        "to_custom": "агенту «{n}»",
        "custom_verb": "передал",
        "did": {
            "multistep": "Передал дело из нескольких шагов",
            "scope": "Передал по теме",
            "calendar": "Проверил календарь",
            "promise": "Время согласовано, обещание записано",
        },
        "last": {
            "needs_you": "Ждёт тебя",
            "working": "В работе",
            "waiting": "Ждёт ответа",
            "done": "Готово",
            "failed": "Не получилось",
        },
        "noted": "Обещание записано",
    },
}


class HandoffBlocked(Exception):
    """``code``: ``cycle`` (the agent is already in the chain) or ``depth`` (too many steps)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ChainStep(BaseModel):
    n: int
    agent: str
    name: str
    did: str
    at: datetime
    receipt_id: str | None = None  # the receipt of what went out after the user's tap, if any


class Chain(BaseModel):
    chain_id: str
    item_id: str
    steps: list[ChainStep]


class _Row(BaseModel):
    from_agent: str
    to_agent: str
    item_id: str
    reason_code: str
    at: datetime


class Handoffs:
    def __init__(self, hub: "Hub") -> None:
        self._hub = hub
        self._db: UserDb = hub.db

    async def _rows(self, chain_id: str) -> list[_Row]:
        async with self._db.execute(
            "SELECT from_agent, to_agent, item_id, reason_code, at FROM handoffs "
            "WHERE user_id=? AND chain_id=? ORDER BY at, rowid",
            (self._db.uid, chain_id),
        ) as cur:
            rows: list[aiosqlite.Row] = list(await cur.fetchall())
        return [_Row(**dict(r)) for r in rows]

    async def _name(self, agent_id: str) -> str:
        lang = self._hub.settings.ui_lang
        names: dict[str, tuple[str, str, str]] = _T[lang]["names"]  # type: ignore[assignment]
        if agent_id in (CALENDAR, PROMISES):
            return names[agent_id][0]
        a = await self._hub.book.get(agent_id)
        return a.name if a else agent_id

    async def _line(self, frm: str, to: str) -> str:
        t = _T[self._hub.settings.ui_lang]
        names: dict[str, tuple[str, str, str]] = t["names"]  # type: ignore[assignment]
        a = names.get(frm)
        b = names.get(to)
        a_nom, verb = (a[0], a[2]) if a else (await self._name(frm), str(t["custom_verb"]))
        b_dat = b[1] if b else str(t["to_custom"]).format(n=await self._name(to))
        return display.fit(str(t["line"]).format(a=a_nom, v=verb, b=b_dat), ITEM_LINE_MAX)

    async def handoff(self, item: Item, to_agent: str, reason_code: str, context: str = "") -> Item:
        """Pass ``item`` to ``to_agent`` and return it for the receiver to store (not stored
        here). ``context`` is the passing agent's own phrase for the task (``was``): the
        receiver starts from it and does not ask the user again. HandoffBlocked: a cycle or a
        chain deeper than ``MAX_DEPTH``; nothing is written then."""
        chain_id = item.chain_id or str(ULID())
        rows = await self._rows(chain_id)
        seen = [rows[0].from_agent, *(r.to_agent for r in rows)] if rows else [item.agent_id]
        if to_agent in seen:
            raise HandoffBlocked("cycle")
        if len(rows) >= MAX_DEPTH:
            raise HandoffBlocked("depth")
        frm = rows[-1].to_agent if rows else item.agent_id
        now = self._hub.now().astimezone(UTC).isoformat()
        await self._db.execute(
            "INSERT INTO handoffs (user_id, id, chain_id, from_agent, to_agent, item_id, "
            "reason_code, at) VALUES (?,?,?,?,?,?,?,?)",
            (self._db.uid, str(ULID()), chain_id, frm, to_agent, item.id, reason_code, now),
        )
        await self._db.commit()
        upd: dict[str, object] = {"chain_id": chain_id, "chain_step": len(rows) + 2}
        if to_agent not in PSEUDO:
            upd |= {"agent_id": to_agent, "handed_from_agent": frm}
            if context:
                upd["was"] = context
        line = await self._line(frm, to_agent)
        await self._hub.publish(
            "agent.handoff",
            {"chain_id": chain_id, "from": frm, "to": to_agent, "item_id": item.id, "line": line},
        )
        log.info("handoff %s %s -> %s (%s)", chain_id, frm, to_agent, reason_code)  # ids only
        return item.model_copy(update=upd)

    async def chain(self, chain_id: str) -> Chain | None:
        """The steps of a chain for the phone screen: agent, what it did, the receipt. No texts."""
        rows = await self._rows(chain_id)
        if not rows:
            return None
        t = _T[self._hub.settings.ui_lang]
        did: dict[str, str] = t["did"]  # type: ignore[assignment]
        last: dict[str, str] = t["last"]  # type: ignore[assignment]
        item = await self._hub.items.get(rows[-1].item_id)
        agents = [rows[0].from_agent, *(r.to_agent for r in rows)]
        at = [rows[0].at, *(r.at for r in rows)]
        steps: list[ChainStep] = []
        for i, agent in enumerate(agents):
            if i < len(rows):
                what = did.get(rows[i].reason_code, "")
            elif agent in PSEUDO:
                what = str(t["noted"])
            else:
                what = last.get(item.state, "") if item else ""
            rid = item.receipt_id if item and item.agent_id == agent else None
            if rid and await self._hub.receipts.get(rid) is None:
                rid = None  # the receipt outlived its retention
            steps.append(
                ChainStep(n=i + 1, agent=agent, name=await self._name(agent), did=what,
                          at=at[i], receipt_id=rid)
            )  # fmt: skip
        return Chain(chain_id=chain_id, item_id=rows[-1].item_id, steps=steps)
