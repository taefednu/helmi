"""Runtime chat exclusions (F16-2): the ``chat_rules`` table behind the chat policy.

``chat_policy.allowed`` reads ``settings.chat_blocklist`` / ``group_allowlist``. This store keeps
those two lists equal to the table (the settings object is shared), so a rule set from the phone
takes effect on the very next message with no restart. The env allowlist only seeds the table once;
the env blocklist is enforced on every start and cannot be lifted from the phone.
"""

from typing import Literal

import aiosqlite

from nod.chat_policy import _norm  # pyright: ignore[reportPrivateUsage]
from nod.settings import Settings

Rule = Literal["block", "allow"]


def keys_of(chat_id: str, usernames: tuple[str, ...] = ()) -> set[str]:
    """Every key a rule for this dialog may be stored under, as ``chat_policy._listed`` matches:
    the marked id, the unmarked id and the usernames (normalised)."""
    keys = {_norm(chat_id), *(_norm(u) for u in usernames)}
    if chat_id.startswith("-100"):
        keys.add(chat_id[4:])
    if chat_id.startswith("-"):
        keys.add(chat_id[1:])
    return keys


class ChatRules:
    def __init__(self, db: aiosqlite.Connection, settings: Settings) -> None:
        self._db, self._s = db, settings
        self._env_block = list(settings.chat_blocklist)  # env wins: always blocked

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
            out: dict[str, Rule] = {r["chat_id"]: r["rule"] for r in await cur.fetchall()}
        out.update({e: "block" for e in self._env_block})
        return out

    async def _stored_keys(self, chat_id: str, usernames: tuple[str, ...]) -> list[str]:
        keys = keys_of(chat_id, usernames)
        async with self._db.execute("SELECT chat_id FROM chat_rules") as cur:
            return [r["chat_id"] for r in await cur.fetchall() if _norm(r["chat_id"]) in keys]

    async def set(
        self, chat_id: str, rule: Rule, title: str, usernames: tuple[str, ...] = ()
    ) -> None:
        for k in await self._stored_keys(chat_id, usernames):  # no stale twin under another key
            await self._db.execute("DELETE FROM chat_rules WHERE chat_id=?", (k,))
        await self._db.execute(
            "INSERT INTO chat_rules (chat_id, rule, title) VALUES (?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET rule=excluded.rule, title=excluded.title",
            (chat_id, rule, title),
        )
        await self._db.commit()
        await self._refresh()

    async def clear(self, chat_id: str, usernames: tuple[str, ...] = ()) -> None:
        """Drops the rule under every key of the dialog (id as marked, unmarked, usernames)."""
        for k in await self._stored_keys(chat_id, usernames):
            await self._db.execute("DELETE FROM chat_rules WHERE chat_id=?", (k,))
        await self._db.commit()
        await self._refresh()

    async def _refresh(self) -> None:
        rules = await self.all()
        self._s.chat_blocklist = [c for c, r in rules.items() if r == "block"]
        self._s.group_allowlist = [c for c, r in rules.items() if r == "allow"]
