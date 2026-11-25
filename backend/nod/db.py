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
    actions     TEXT NOT NULL,
    run_at      TEXT,
    finished_at TEXT,
    summary     TEXT,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS cards_status_created ON cards (status, created_at);
CREATE TABLE IF NOT EXISTS pairs (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    fails       INTEGER NOT NULL DEFAULT 0,
    token       TEXT,
    client      TEXT
);
CREATE TABLE IF NOT EXISTS tokens (
    token       TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL
);
"""


# Columns added after the first schema: an existing database gets them via ALTER TABLE.
_LATE_COLUMNS = {
    "cards": ("run_at", "finished_at", "summary", "error"),
    "pairs": ("client",),
}


async def open_db(path: Path | str) -> aiosqlite.Connection:
    """Open the database (``:memory:`` allowed) and ensure the schema exists."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row
    await db.executescript(SCHEMA)
    for table, cols in _LATE_COLUMNS.items():
        async with db.execute(f"PRAGMA table_info({table})") as cur:
            have = {r["name"] for r in await cur.fetchall()}
        for col in cols:
            if col not in have:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
    await db.commit()
    return db
