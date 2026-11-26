"""Runtime chat exclusions (F16-2): the ``chat_rules`` table behind the chat policy.

``chat_policy.allowed`` reads ``settings.chat_blocklist`` / ``group_allowlist``. This store keeps
those two lists equal to the table (the settings object is shared), so a rule set from the phone
takes effect on the very next message with no restart. The env lists only seed the table once.
"""

from typing import Literal

import aiosqlite

from nod.settings import Settings

Rule = Literal["block", "allow"]


class ChatRules:
    def __init__(self, db: aiosqlite.Connection, settings: Settings) -> None:
        self._db, self._s = db, settings

    async def seed(self) -> None:
        """First start only (``user_version`` 0): env entries become rows. Later the table rules."""
        async with self._db.execute("PRAGMA user_version") as cur:
            row = await cur.fetchone()
        if row is not None and row[0] == 0:
            seeds: tuple[tuple[Rule, list[str]], ...] = (
                ("block", self._s.chat_blocklist),
                ("allow", self._s.group_allowlist),
            )
            for rule, entries in seeds:
                for e in entries:
                    await self._db.execute(
                        "INSERT OR IGNORE INTO chat_rules (chat_id, rule, title) VALUES (?,?,?)",
                        (e, rule, e),
                    )
            await self._db.execute("PRAGMA user_version = 1")
            await self._db.commit()
        await self._refresh()

    async def all(self) -> dict[str, Rule]:
        async with self._db.execute("SELECT chat_id, rule FROM chat_rules") as cur:
            return {r["chat_id"]: r["rule"] for r in await cur.fetchall()}

    async def set(self, chat_id: str, rule: Rule, title: str) -> None:
        await self._db.execute(
            "INSERT INTO chat_rules (chat_id, rule, title) VALUES (?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET rule=excluded.rule, title=excluded.title",
            (chat_id, rule, title),
        )
        await self._db.commit()
        await self._refresh()

    async def clear(self, chat_id: str) -> None:
        await self._db.execute("DELETE FROM chat_rules WHERE chat_id=?", (chat_id,))
        await self._db.commit()
        await self._refresh()

    async def _refresh(self) -> None:
        rules = await self.all()
        self._s.chat_blocklist = [c for c, r in rules.items() if r == "block"]
        self._s.group_allowlist = [c for c, r in rules.items() if r == "allow"]
