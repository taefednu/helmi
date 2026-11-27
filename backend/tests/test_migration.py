"""F25: a database from before multi-user opens, and everything in it belongs to the owner u1."""

from pathlib import Path

import aiosqlite

from nod.db import OWNER_ID, UserDb, open_db
from nod.queue import Queue
from tests.old_schema import OLD_SCHEMA

# one row per table of the old database; every cell is a placeholder the tables accept
OLD_ROWS = [
    "INSERT INTO cards (id, version, status, created_at, source, from_, gist, proposal, preview,"
    " actions) VALUES ('c1', 1, 'pending', '2026-11-26T10:00:00+00:00', 'incoming', 'Amal', 'g',"
    " 'p', 'v', '[]')",
    "INSERT INTO pairs (id, code, expires_at, token) VALUES ('p-paired', '111111', 'x', 'tok-1')",
    "INSERT INTO pairs (id, code, expires_at) VALUES ('p-waiting', '222222', 'x')",
    "INSERT INTO bot_chat (id, chat_id) VALUES (1, 777)",
    "INSERT INTO tokens (token, created_at) VALUES ('tok-1', 'x')",
    "INSERT INTO phone_links (hash, expires_at) VALUES ('h-link', 'x')",
    "INSERT INTO phone_sessions (hash, expires_at) VALUES ('h-sess', 'x')",
    "INSERT INTO mcp_keys (id, hash, label, created_at) VALUES ('k1', 'h-key', 'AI', 'x')",
    "INSERT INTO items (id, agent_id, title, line, state, was, now, updated_at) VALUES"
    " ('i1', 'errands', 't', 'l', 'waiting', 'w', 'n', 'x')",
    "INSERT INTO prefs (key, value) VALUES ('lang', 'ru')",
    "INSERT INTO agents (id, name, icon_key, kind, instruction, rules, enabled, paused,"
    " display_mode, created_via, created_at) VALUES ('inbox', 'Inbox', 'inbox', 'base', '', '[]',"
    " 1, 0, 'cards', 'seed', 'x')",
    "INSERT INTO memory_nodes (section, drive_id) VALUES ('root', 'd1')",
    "INSERT INTO people_docs (chat_id, doc_id) VALUES ('5', 'doc1')",
    "INSERT INTO memory_facts (id, section, text, source, status, created_at) VALUES"
    " ('f1', 'style', 'short', 'chat', 'proposed', 'x')",
    "INSERT INTO receipts (id, card_id, kind, target, at, text, ref) VALUES"
    " ('r1', 'c1', 'tg.message', 'Amal', 'x', 't', '1')",
    "INSERT INTO errands (item_id, chat_id, chat_title, goal) VALUES ('i1', '5', 'Amal', 'g')",
    "INSERT INTO promises (id, direction, chat_id, counterpart, what, keywords, due_at, state,"
    " source_msg_id) VALUES ('pr1', 'mine', '5', 'Amal', 'w', '[]', 'x', 'open', 9)",
    "INSERT INTO chat_rules (chat_id, rule, title) VALUES ('77', 'block', 'Spam')",
    "INSERT INTO agent_history (id, agent_id, at, source, summary, before, after) VALUES"
    " ('h1', 'inbox', 'x', 'phone', 's', '{}', '{}')",
    "INSERT INTO nudges (day, n) VALUES ('2026-11-26', 2)",
    "PRAGMA user_version = 1",
]
TABLES = (
    "cards", "pairs", "tokens", "phone_links", "phone_sessions", "mcp_keys", "items", "prefs",
    "agents", "memory_nodes", "people_docs", "memory_facts", "receipts", "errands", "promises",
    "chat_rules", "agent_history", "nudges",
)  # fmt: skip


async def make_old(path: Path) -> None:
    old = await aiosqlite.connect(path)
    await old.executescript(OLD_SCHEMA)
    for sql in OLD_ROWS:
        await old.execute(sql)
    await old.commit()
    await old.close()


async def count(db: aiosqlite.Connection, table: str, where: str = "1") -> int:
    async with db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}") as cur:
        row = await cur.fetchone()
    assert row is not None
    return int(row[0])


# tz: F25 migration (v3 B2)
async def test_old_database_everything_goes_to_the_owner_and_the_start_is_repeatable(
    tmp_path: Path,
) -> None:
    path = tmp_path / "old.sqlite"
    await make_old(path)

    for _ in range(2):  # the second start must change nothing (idempotent)
        db = await open_db(path)
        for t in TABLES:
            total = await count(db, t)
            mine = await count(db, t, "user_id = 'u1'")
            if t == "chat_rules":  # F27: the rows moved to privacy_rules, the old table is empty
                assert total == 0
                assert await count(
                    db, "privacy_rules", "user_id='u1' AND ref='77' AND effect='deny' AND tg_id=77"
                ) == 1  # fmt: skip
                continue
            assert total >= 1, t
            if t == "pairs":  # a code nobody confirmed yet belongs to no one
                assert (total, mine) == (2, 1)
            else:
                assert total == mine, t
        async with db.execute("SELECT * FROM users") as cur:
            users = await cur.fetchall()
        assert [(u["id"], u["tg_user_id"], u["bot_chat_id"]) for u in users] == [("u1", 777, 777)]
        async with db.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
            names = {r["name"] for r in await cur.fetchall()}
        assert not {n for n in names if n.endswith("__old")} and "bot_chat" not in names
        # the old marker "env chat lists already seeded" survives as a per-user preference
        assert await count(db, "prefs", "user_id='u1' AND key='rules_seeded'") == 1
        # and the stores of u1 read the old rows
        card = await Queue(UserDb(db, OWNER_ID), 120).get("c1")
        assert card is not None and card.from_ == "Amal"
        await db.close()
    assert (tmp_path / "old.sqlite.pre-f25").exists()  # the copy taken before the rebuild


async def test_new_database_has_only_the_owner_and_no_leftovers() -> None:
    db = await open_db(":memory:")
    async with db.execute("SELECT id, pending FROM users") as cur:
        assert [tuple(r) for r in await cur.fetchall()] == [("u1", 0)]
    await db.close()
