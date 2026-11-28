"""Items (agent errands), receipts and agents on SQLite (CP2 C1, NF-4).

Items hold only the agent's own phrases and receipts only the user's outgoing text: no raw text
of a correspondent is stored (INV-5). Time comes in as an aware ``now``.
"""

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import aiosqlite

from nod.agent.factory import Avatar
from nod.db import UserDb
from nod.schemas import AgentTile, IconKey, Item, Receipt

_ITEM_COLS = (
    "id, agent_id, title, with_, line, state, was, now, ask, act, card_id, receipt_id, updated_at, "
    "chain_id, chain_step, handed_from_agent"
)
_OPEN = ("needs_you", "working", "waiting", "failed")

# Names of the two base agents by NOD_LANG; "quiet" is the tile line when nothing needs the user.
_BASE: dict[str, dict[str, str]] = {
    "en": {
        "inbox": "Inbox",
        "errands": "Errands",
        "quiet": "All quiet",
        "waiting": "{n} waiting",
        "needs": "{n} needs you",
    },
    "ru": {
        "inbox": "Входящие",
        "errands": "Поручения",
        "quiet": "Всё спокойно",
        "waiting": "Ждут: {n}",
        "needs": "Ждёт тебя: {n}",
    },
}
_BASE_ICON: dict[str, IconKey] = {"inbox": "inbox", "errands": "errands"}


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()  # UTC ISO strings sort in time order


def _item(row: aiosqlite.Row) -> Item:
    d: dict[str, Any] = dict(row)
    return Item.model_validate(d)  # `with_` is accepted by name (populate_by_name)


class ItemStore:
    def __init__(self, db: UserDb) -> None:
        self._db = db

    async def upsert(self, item: Item) -> None:
        await self._db.execute(
            f"INSERT OR REPLACE INTO items (user_id, {_ITEM_COLS}, born_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
            "COALESCE((SELECT born_at FROM items WHERE user_id=? AND id=?), ?))",
            (
                self._db.uid, item.id, item.agent_id, item.title, item.with_, item.line,
                item.state, item.was,
                item.now, item.ask, item.act, item.card_id, item.receipt_id, _ts(item.updated_at),
                item.chain_id, item.chain_step, item.handed_from_agent,
                self._db.uid, item.id, _ts(item.updated_at),
            ),
        )  # fmt: skip
        await self._db.commit()

    async def get(self, item_id: str) -> Item | None:
        async with self._db.execute(
            f"SELECT {_ITEM_COLS} FROM items WHERE user_id=? AND id=?", (self._db.uid, item_id)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else _item(row)

    async def by_card(self, card_id: str) -> Item | None:
        async with self._db.execute(
            f"SELECT {_ITEM_COLS} FROM items WHERE user_id=? AND card_id=? "
            "ORDER BY updated_at DESC LIMIT 1",
            (self._db.uid, card_id),
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else _item(row)

    async def by_agent(self, agent_id: str) -> list[Item]:
        async with self._db.execute(
            f"SELECT {_ITEM_COLS} FROM items WHERE user_id=? AND agent_id=? "
            "ORDER BY updated_at, id",
            (self._db.uid, agent_id),
        ) as cur:
            return [_item(r) for r in await cur.fetchall()]

    async def list_for_hello(self, now: datetime) -> list[Item]:
        """Every open item plus the ones done today (day boundaries in ``now``'s timezone)."""
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        marks = ",".join("?" * len(_OPEN))
        sql = (
            f"SELECT {_ITEM_COLS} FROM items WHERE user_id=? AND (state IN ({marks}) "
            "OR (state='done' AND updated_at>=? AND updated_at<?)) ORDER BY updated_at, id"
        )
        args = (self._db.uid, *_OPEN, _ts(start), _ts(start + timedelta(days=1)))
        async with self._db.execute(sql, args) as cur:
            return [_item(r) for r in await cur.fetchall()]


class ReceiptStore:
    def __init__(self, db: UserDb) -> None:
        self._db = db

    async def add(self, r: Receipt) -> None:
        await self._db.execute(
            "INSERT INTO receipts (user_id, id, card_id, kind, target, at, text, ref, read) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (self._db.uid, r.id, r.card_id, r.kind, r.target, _ts(r.at), r.text, r.ref,
             None if r.read is None else int(r.read)),
        )  # fmt: skip
        await self._db.commit()

    async def get(self, receipt_id: str) -> Receipt | None:
        async with self._db.execute(
            "SELECT * FROM receipts WHERE user_id=? AND id=?", (self._db.uid, receipt_id)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        d: dict[str, Any] = dict(row)
        d.pop("user_id")
        d["read"] = None if d["read"] is None else bool(d["read"])
        return Receipt.model_validate(d)


class AgentStore:
    def __init__(self, db: UserDb, lang: Literal["en", "ru"]) -> None:
        self._db, self._names = db, _BASE[lang]
        self._seeded = False

    async def set_lang(self, lang: Literal["en", "ru"]) -> None:
        """F21-1: tiles and the names of the base agents follow the interface language."""
        self._names = _BASE[lang]
        for id_ in ("inbox", "errands"):
            await self._db.execute(
                "UPDATE agents SET name=? WHERE user_id=? AND id=? AND kind='base'",
                (self._names[id_], self._db.uid, id_),
            )
        await self._db.commit()

    async def seed(self, now: datetime) -> None:
        """First start: the base agents ``inbox`` and ``errands``. Idempotent."""
        for i, (id_, mode) in enumerate((("inbox", "cards"), ("errands", "compact"))):
            await self._db.execute(
                "INSERT OR IGNORE INTO agents (user_id, id, name, icon_key, kind, instruction, "
                "rules, "
                "enabled, paused, display_mode, created_via, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (self._db.uid, id_, self._names[id_], _BASE_ICON[id_], "base", "", "[]", 1, 0,
                 mode, "seed",
                 _ts(now + timedelta(microseconds=i))),
            )  # fmt: skip
        await self._db.commit()
        self._seeded = True

    async def tiles(
        self, now: datetime, pending: Mapping[str, int], items: list[Item]
    ) -> list[AgentTile]:
        """Tiles of S1. ``pending``: pending cards per agent id (``inbox`` for a card without
        one). ``inbox`` counts those; ``errands`` its items that need the user; a custom agent
        both."""
        if not self._seeded:  # once per start, not on every push
            await self.seed(now)
        async with self._db.execute(
            "SELECT id, name, icon_key, paused, display_mode, kind FROM agents "
            "WHERE user_id=? AND enabled=1 ORDER BY created_at, id",
            (self._db.uid,),
        ) as cur:
            rows = await cur.fetchall()
        async with self._db.execute(
            "SELECT key, value FROM prefs WHERE user_id=? AND key LIKE 'persona:%'", (self._db.uid,)
        ) as cur:
            avatars = {
                p["key"].removeprefix("persona:"): Avatar.model_validate(
                    json.loads(p["value"]).get("avatar", {})
                )
                for p in await cur.fetchall()
            }
        out: list[AgentTile] = []
        for r in rows:
            av = avatars.get(r["id"])
            mine = [i for i in items if i.agent_id == r["id"] and i.state == "needs_you"]
            cards = 0 if r["id"] == "errands" else pending.get(r["id"], 0)
            n = cards + len(mine)
            if mine and r["kind"] == "custom":  # the agent's note stays in the list, not the tile
                line = self._names["needs"].format(n=n)
            elif mine:
                line = mine[-1].line
            else:
                line = self._names["waiting"].format(n=n) if n else self._names["quiet"]
            out.append(
                AgentTile(
                    id=r["id"], name=r["name"], icon_key=r["icon_key"], line=line, needs_you=n,
                    paused=True if r["paused"] else None, display_mode=r["display_mode"],
                    character=av.key if av and av.kind == "hero" else None,
                    avatar=av.model_dump(exclude_none=True) if av else None,
                )
            )  # fmt: skip
        return out
