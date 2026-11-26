"""SQLite connection and schema. Tables are added here (cards, pairs, tokens)."""

from datetime import UTC, datetime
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
CREATE TABLE IF NOT EXISTS bot_chat (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    chat_id     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
    token       TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL
);
-- Phone sign-in: one-time links and sessions, only sha256 of the secret is stored.
CREATE TABLE IF NOT EXISTS phone_links (
    hash        TEXT PRIMARY KEY,
    expires_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS phone_sessions (
    hash        TEXT PRIMARY KEY,
    expires_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_keys (
    id            TEXT PRIMARY KEY,
    hash          TEXT NOT NULL UNIQUE,
    label         TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    revoked_at    TEXT,
    last_used_at  TEXT
);
CREATE TABLE IF NOT EXISTS items (
    id          TEXT PRIMARY KEY,
    agent_id    TEXT NOT NULL,
    title       TEXT NOT NULL,
    with_       TEXT,
    line        TEXT NOT NULL,
    state       TEXT NOT NULL,
    was         TEXT NOT NULL,
    now         TEXT NOT NULL,
    ask         TEXT,
    card_id     TEXT,
    receipt_id  TEXT,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS items_agent ON items (agent_id, updated_at);
CREATE TABLE IF NOT EXISTS prefs (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agents (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    icon_key     TEXT NOT NULL,
    kind         TEXT NOT NULL,
    instruction  TEXT NOT NULL,
    rules        TEXT NOT NULL,
    enabled      INTEGER NOT NULL,
    paused       INTEGER NOT NULL,
    display_mode TEXT NOT NULL,
    created_via  TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
-- F13: ids of the Helmi Memory folder and its sections on Drive (ids only, never text).
CREATE TABLE IF NOT EXISTS memory_nodes (
    section  TEXT PRIMARY KEY,
    drive_id TEXT NOT NULL
);
-- people notes bound to the stable Telegram peer id, never to a display name (ids only).
CREATE TABLE IF NOT EXISTS people_docs (
    chat_id TEXT PRIMARY KEY,
    doc_id  TEXT NOT NULL
);
-- F13-4: facts the agent proposes to remember; its own short phrase, never a message text (INV-5).
-- chat_id/title only for section 'people' (the note is bound to the chat id, never to a name).
CREATE TABLE IF NOT EXISTS memory_facts (
    id         TEXT PRIMARY KEY,
    section    TEXT NOT NULL,
    text       TEXT NOT NULL,
    source     TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('proposed', 'confirmed', 'rejected')),
    created_at TEXT NOT NULL,
    chat_id    TEXT NOT NULL DEFAULT '',
    title      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS receipts (
    id          TEXT PRIMARY KEY,
    card_id     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    target      TEXT NOT NULL,
    at          TEXT NOT NULL,
    text        TEXT NOT NULL,
    ref         TEXT NOT NULL,
    read        INTEGER
);
-- Backend-only bookkeeping of errands (item -> chat) and the daily nudge counter (F17-1).
-- Ids, a chat title and the agent's own paraphrase of the goal; never a correspondent's text.
CREATE TABLE IF NOT EXISTS errands (
    item_id       TEXT PRIMARY KEY,
    chat_id       TEXT NOT NULL,
    chat_title    TEXT NOT NULL,
    goal          TEXT NOT NULL,
    waiting_since TEXT,
    nudged_at     TEXT
);
CREATE INDEX IF NOT EXISTS errands_chat ON errands (chat_id);
-- F9 promises: ids, the counterpart's display name and the agent's own short phrase of what was
-- promised and the search words for a file; never the message text (INV-5).
CREATE TABLE IF NOT EXISTS promises (
    id            TEXT PRIMARY KEY,
    direction     TEXT NOT NULL,
    chat_id       TEXT NOT NULL,
    counterpart   TEXT NOT NULL,
    what          TEXT NOT NULL,
    keywords      TEXT NOT NULL,
    due_at        TEXT NOT NULL,
    state         TEXT NOT NULL,
    source_msg_id INTEGER NOT NULL,
    linked_file   TEXT,
    item_id       TEXT,
    UNIQUE (chat_id, source_msg_id)
);
-- F16-2: chat exclusions set at runtime; title is the chat's display name (never message text).
CREATE TABLE IF NOT EXISTS chat_rules (
    chat_id TEXT PRIMARY KEY,
    rule    TEXT NOT NULL CHECK (rule IN ('block', 'allow')),
    title   TEXT NOT NULL
);
-- F12-2: history of instruction/rules changes of an agent. Only the agent's own instruction text
-- and the user's rules; the summary phrase is the agent's, never a message text (INV-5).
CREATE TABLE IF NOT EXISTS agent_history (
    id       TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    at       TEXT NOT NULL,
    source   TEXT NOT NULL CHECK (source IN ('glasses', 'phone')),
    summary  TEXT NOT NULL,
    before   TEXT NOT NULL,
    after    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS agent_history_agent ON agent_history (agent_id, at);
CREATE TABLE IF NOT EXISTS nudges (
    day  TEXT PRIMARY KEY,
    n    INTEGER NOT NULL
);
"""


# Columns added after the first schema: an existing database gets them via ALTER TABLE.
_LATE_COLUMNS = {
    "cards": ("run_at", "finished_at", "summary", "error", "agent_id", "retry"),
    "pairs": ("client",),
    # born_at: when an errand/promise first appeared; the 14-day cap counts from it (INV-5)
    "items": ("born_at",),
    "promises": ("born_at",),
    # access_sections: JSON list of memory sections, NULL = the default; scope/triggers/
    # allowed_actions: JSON, NULL = a base agent's role; when_to_call: text (CP4, F11)
    "agents": ("access_sections", "scope", "triggers", "allowed_actions", "when_to_call"),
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
    # CP4: the errands list screen is the spec's `compact` view (was the internal 'items')
    await db.execute("UPDATE agents SET display_mode='compact' WHERE display_mode='items'")
    await db.commit()
    return db


async def purge_texts(db: aiosqlite.Connection, cutoff: datetime) -> None:
    """INV-5: text the agent wrote (card, receipt, errand, promise) lives NOD_TEXT_RETENTION_HOURS.

    Rows are deleted, not blanked: nothing reads them after the window. Cards still in work and
    errands/promises still open are kept (crash recovery, NF-4): they are live, not history.
    """
    c = cutoff.astimezone(UTC).isoformat()  # UTC ISO strings sort in time order
    await db.execute(
        "DELETE FROM cards WHERE status NOT IN ('thinking','pending','approved','executing') "
        "AND COALESCE(finished_at, created_at) < ?", (c,))  # fmt: skip
    await db.execute("DELETE FROM receipts WHERE at < ?", (c,))
    await db.execute(
        "DELETE FROM errands WHERE item_id IN (SELECT id FROM items WHERE state='done' "
        "AND updated_at < ?)", (c,))  # fmt: skip
    await db.execute("DELETE FROM items WHERE state='done' AND updated_at < ?", (c,))
    await db.execute(
        "DELETE FROM promises WHERE state IN ('done','dismissed') AND due_at < ?", (c,)
    )
    await db.commit()
