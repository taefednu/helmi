"""SQLite connection and schema. Tables are added here (cards, pairs, tokens)."""

from pathlib import Path

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
    id          TEXT PRIMARY KEY,
    version     INTEGER NOT NULL,
    status      TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    pending_at  TEXT,
    source      TEXT NOT NULL,
    from_       TEXT NOT NULL,
    gist        TEXT NOT NULL,
    proposal    TEXT NOT NULL,
    preview     TEXT NOT NULL,
    actions     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cards_status_created ON cards (status, created_at);
CREATE TABLE IF NOT EXISTS pairs (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    fails       INTEGER NOT NULL DEFAULT 0,
    token       TEXT
);
CREATE TABLE IF NOT EXISTS tokens (
    token       TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL
);
"""


async def open_db(path: Path | str) -> aiosqlite.Connection:
    """Open the database (``:memory:`` allowed) and ensure the schema exists."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row
    await db.executescript(SCHEMA)
    await db.commit()
    return db
