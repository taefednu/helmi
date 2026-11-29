"""SQLite connection, schema and the per-user door to it (F25, INV-10b)."""

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
from aiosqlite.context import Result

OWNER_ID = "u1"  # the owner (Ilian): the user every pre-F25 row belongs to

SCHEMA = """
-- F25: every data table carries user_id; unique keys are composite (user_id, ...).
CREATE TABLE IF NOT EXISTS users (
    id                    TEXT PRIMARY KEY,
    tg_user_id            INTEGER UNIQUE,
    bot_chat_id           INTEGER,
    ui_lang               TEXT,
    reader_langs          TEXT,
    plan                  TEXT DEFAULT 'pro',
    privacy_mode          TEXT DEFAULT 'all_except',
    quiet_until           TEXT,
    paused                INTEGER DEFAULT 0,
    spend_limit_tokens_day INTEGER,
    created_at            TEXT,
    pending               INTEGER NOT NULL DEFAULT 0
);
-- F25-3: tokens the model spent, per user and local day (numbers only).
CREATE TABLE IF NOT EXISTS spend (
    user_id TEXT NOT NULL,
    day     TEXT NOT NULL,
    tokens  INTEGER NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS cards (
    user_id     TEXT NOT NULL,
    id          TEXT NOT NULL,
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
    error       TEXT,
    agent_id    TEXT,
    retry       TEXT,
    PRIMARY KEY (user_id, id)
);
CREATE INDEX IF NOT EXISTS cards_status_created ON cards (user_id, status, created_at);
CREATE TABLE IF NOT EXISTS pairs (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    fails       INTEGER NOT NULL DEFAULT 0,
    token       TEXT,
    client      TEXT,
    user_id     TEXT  -- NULL until a phone session of a user confirms the code
);
CREATE TABLE IF NOT EXISTS tokens (
    token       TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
-- Phone sign-in: one-time links and sessions, only sha256 of the secret is stored.
CREATE TABLE IF NOT EXISTS phone_links (
    hash        TEXT PRIMARY KEY,
    expires_at  TEXT NOT NULL,
    user_id     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS phone_sessions (
    hash        TEXT PRIMARY KEY,
    expires_at  TEXT NOT NULL,
    user_id     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_keys (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    hash          TEXT NOT NULL UNIQUE,
    label         TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    revoked_at    TEXT,
    last_used_at  TEXT
);
CREATE TABLE IF NOT EXISTS items (
    user_id     TEXT NOT NULL,
    id          TEXT NOT NULL,
    agent_id    TEXT NOT NULL,
    title       TEXT NOT NULL,
    with_       TEXT,
    line        TEXT NOT NULL,
    state       TEXT NOT NULL,
    was         TEXT NOT NULL,
    now         TEXT NOT NULL,
    ask         TEXT,
    act         TEXT,
    card_id     TEXT,
    receipt_id  TEXT,
    updated_at  TEXT NOT NULL,
    born_at     TEXT,
    chain_id    TEXT,
    chain_step  INTEGER,
    handed_from_agent TEXT,
    PRIMARY KEY (user_id, id)
);
CREATE INDEX IF NOT EXISTS items_agent ON items (user_id, agent_id, updated_at);
CREATE TABLE IF NOT EXISTS prefs (
    user_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS agents (
    user_id      TEXT NOT NULL,
    id           TEXT NOT NULL,
    name         TEXT NOT NULL,
    icon_key     TEXT NOT NULL,
    kind         TEXT NOT NULL,
    instruction  TEXT NOT NULL,
    rules        TEXT NOT NULL,
    enabled      INTEGER NOT NULL,
    paused       INTEGER NOT NULL,
    display_mode TEXT NOT NULL,
    created_via  TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    -- access_sections: JSON list of memory sections, NULL = the default; scope/triggers/
    -- allowed_actions: JSON, NULL = a base agent's role; when_to_call: text (CP4, F11)
    access_sections TEXT,
    scope        TEXT,
    triggers     TEXT,
    allowed_actions TEXT,
    when_to_call TEXT,
    PRIMARY KEY (user_id, id)
);
-- F13: ids of the Helmi Memory folder and its sections on Drive (ids only, never text).
CREATE TABLE IF NOT EXISTS memory_nodes (
    user_id  TEXT NOT NULL,
    section  TEXT NOT NULL,
    drive_id TEXT NOT NULL,
    PRIMARY KEY (user_id, section)
);
-- people notes bound to the stable Telegram peer id, never to a display name (ids only).
CREATE TABLE IF NOT EXISTS people_docs (
    user_id TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    doc_id  TEXT NOT NULL,
    PRIMARY KEY (user_id, chat_id)
);
-- F13-4: facts the agent proposes to remember; its own short phrase, never a message text (INV-5).
-- chat_id/title only for section 'people' (the note is bound to the chat id, never to a name).
CREATE TABLE IF NOT EXISTS memory_facts (
    user_id    TEXT NOT NULL,
    id         TEXT NOT NULL,
    section    TEXT NOT NULL,
    text       TEXT NOT NULL,
    source     TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('proposed', 'confirmed', 'rejected')),
    created_at TEXT NOT NULL,
    chat_id    TEXT NOT NULL DEFAULT '',
    title      TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, id)
);
CREATE TABLE IF NOT EXISTS receipts (
    user_id     TEXT NOT NULL,
    id          TEXT NOT NULL,
    card_id     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    target      TEXT NOT NULL,
    at          TEXT NOT NULL,
    text        TEXT NOT NULL,
    ref         TEXT NOT NULL,
    read        INTEGER,
    PRIMARY KEY (user_id, id)
);
-- Backend-only bookkeeping of errands (item -> chat) and the daily nudge counter (F17-1).
-- Ids, a chat title and the agent's own paraphrase of the goal; never a correspondent's text.
CREATE TABLE IF NOT EXISTS errands (
    user_id       TEXT NOT NULL,
    item_id       TEXT NOT NULL,
    chat_id       TEXT NOT NULL,
    chat_title    TEXT NOT NULL,
    goal          TEXT NOT NULL,
    waiting_since TEXT,
    nudged_at     TEXT,
    PRIMARY KEY (user_id, item_id)
);
CREATE INDEX IF NOT EXISTS errands_chat ON errands (user_id, chat_id);
-- F23 handoffs: who passed a task to whom. Ids and a reason code only, never a text (INV-5).
CREATE TABLE IF NOT EXISTS handoffs (
    user_id     TEXT NOT NULL,
    id          TEXT NOT NULL,
    chain_id    TEXT NOT NULL,
    from_agent  TEXT NOT NULL,
    to_agent    TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    at          TEXT NOT NULL,
    PRIMARY KEY (user_id, id)
);
CREATE INDEX IF NOT EXISTS handoffs_chain ON handoffs (user_id, chain_id, at);
-- F9 promises: ids, the counterpart's display name and the agent's own short phrase of what was
-- promised and the search words for a file; never the message text (INV-5).
CREATE TABLE IF NOT EXISTS promises (
    user_id       TEXT NOT NULL,
    id            TEXT NOT NULL,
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
    born_at       TEXT,
    PRIMARY KEY (user_id, id),
    UNIQUE (user_id, chat_id, source_msg_id)
);
-- F16-2: chat exclusions set at runtime; title is the chat's display name (never message text).
CREATE TABLE IF NOT EXISTS chat_rules (
    user_id TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    rule    TEXT NOT NULL CHECK (rule IN ('block', 'allow')),
    title   TEXT NOT NULL,
    PRIMARY KEY (user_id, chat_id)
);
-- F27: what Helmi may read. kind 'folder': ref = the Telegram folder id; kind 'chat': ref = the
-- chat key as the user knows it (marked id or @username); tg_id = ref when it is a number.
-- Replaces chat_rules (its rows are moved here once, see _migrate).
CREATE TABLE IF NOT EXISTS privacy_rules (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    kind    TEXT NOT NULL CHECK (kind IN ('folder', 'chat')),
    ref     TEXT NOT NULL,
    tg_id   INTEGER,
    effect  TEXT NOT NULL CHECK (effect IN ('allow', 'deny')),
    title   TEXT NOT NULL,
    UNIQUE (user_id, kind, ref)
);
-- F27-4: how many messages of a readable chat came on a day. Numbers and the chat's display
-- name only, never a text; a chat that is not read gets no row at all.
CREATE TABLE IF NOT EXISTS read_counters (
    user_id TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    day     TEXT NOT NULL,
    count   INTEGER NOT NULL,
    last_at TEXT NOT NULL,
    title   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, chat_id, day)
);
-- F12-2: history of instruction/rules changes of an agent. Only the agent's own instruction text
-- and the user's rules; the summary phrase is the agent's, never a message text (INV-5).
CREATE TABLE IF NOT EXISTS agent_history (
    user_id  TEXT NOT NULL,
    id       TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    at       TEXT NOT NULL,
    source   TEXT NOT NULL CHECK (source IN ('glasses', 'phone')),
    summary  TEXT NOT NULL,
    before   TEXT NOT NULL,
    after    TEXT NOT NULL,
    PRIMARY KEY (user_id, id)
);
CREATE INDEX IF NOT EXISTS agent_history_agent ON agent_history (user_id, agent_id, at);
-- F33: the language of a chat's thread (detect_lang cache) and the languages the user writes in
-- (a code and the last day it was seen, never a text). reader_langs in users NULL = automatic.
CREATE TABLE IF NOT EXISTS chats (
    user_id     TEXT NOT NULL,
    chat_id     TEXT NOT NULL,
    thread_lang TEXT,
    PRIMARY KEY (user_id, chat_id)
);
CREATE TABLE IF NOT EXISTS own_langs (
    user_id TEXT NOT NULL,
    lang    TEXT NOT NULL,
    last_at TEXT NOT NULL,
    PRIMARY KEY (user_id, lang)
);
-- F28: the summary of a group (the agent's own words), kept NOD_TEXT_RETENTION_HOURS.
CREATE TABLE IF NOT EXISTS group_digests (
    user_id      TEXT NOT NULL,
    id           TEXT NOT NULL,
    chat_id      TEXT NOT NULL,
    period_start TEXT NOT NULL,
    summary      TEXT NOT NULL,
    mentions     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, id)
);
CREATE TABLE IF NOT EXISTS nudges (
    user_id TEXT NOT NULL,
    day  TEXT NOT NULL,
    n    INTEGER NOT NULL,
    PRIMARY KEY (user_id, day)
);
-- F24 agent recipes: shared across users by a code, so it is NOT per-user (the owner is a column,
-- the registry code in recipes.py looks across users). The payload is a whitelist of the agent's
-- own settings; chats, memory, exceptions and history never get here.
CREATE TABLE IF NOT EXISTS agent_recipes (
    code          TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL,
    agent_id      TEXT NOT NULL,
    payload       TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    imports_count INTEGER NOT NULL DEFAULT 0,
    UNIQUE (owner_user_id, agent_id)
);
"""

# Tables whose rows gained user_id in F25: an old table is rebuilt (a primary key cannot be
# changed by ALTER) and its rows go to the owner.
_USER_TABLES = (
    "cards", "pairs", "tokens", "phone_links", "phone_sessions", "mcp_keys", "items", "prefs",
    "agents", "memory_nodes", "people_docs", "memory_facts", "receipts", "errands", "promises",
    "chat_rules", "agent_history", "nudges",
)  # fmt: skip
_COPY_VALUE_SQL = {"pairs": f"CASE WHEN token IS NULL THEN NULL ELSE '{OWNER_ID}' END"}
_OLD = "__old"
_UID = re.compile(r"\buser_id\b")


class UserDb:
    """The only door to a user's rows: bound to one ``user_id`` at construction, so a store
    cannot be built without one (INV-10b), and a statement that does not name ``user_id`` is
    refused at run time. Statements add ``uid`` to their own WHERE / VALUES."""

    def __init__(self, conn: aiosqlite.Connection, user_id: str) -> None:
        self._conn, self.uid = conn, user_id

    def execute(
        self, sql: str, params: tuple[object, ...] | list[object] = ()
    ) -> Result[aiosqlite.Cursor]:
        if _UID.search(sql) is None:
            raise ValueError("statement without user_id")
        return self._conn.execute(sql, params)

    async def commit(self) -> None:
        await self._conn.commit()

    # the users table is keyed by ``id`` (it IS the user): its two columns of this user, only here
    async def privacy_mode(self) -> str | None:
        async with self._conn.execute(
            "SELECT privacy_mode FROM users WHERE id=?", (self.uid,)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else row["privacy_mode"]

    async def set_privacy_mode(self, mode: str) -> None:
        await self._conn.execute("UPDATE users SET privacy_mode=? WHERE id=?", (mode, self.uid))

    async def reader_langs(self) -> str | None:
        async with self._conn.execute(
            "SELECT reader_langs FROM users WHERE id=?", (self.uid,)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else row["reader_langs"]

    async def set_reader_langs(self, raw: str | None) -> None:
        await self._conn.execute("UPDATE users SET reader_langs=? WHERE id=?", (raw, self.uid))
        await self._conn.commit()


async def _cols(db: aiosqlite.Connection, table: str) -> set[str]:
    async with db.execute(f"PRAGMA table_info({table})") as cur:
        return {r["name"] for r in await cur.fetchall()}


async def _tables(db: aiosqlite.Connection) -> set[str]:
    async with db.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
        return {r["name"] for r in await cur.fetchall()}


async def _migrate(db: aiosqlite.Connection) -> None:
    """Pre-F25 database -> every row to the owner ``u1``. Idempotent and restartable: a table
    is renamed ``x__old``, the schema creates the new ``x``, rows are copied, ``x__old`` is
    dropped; after a crash the leftovers are copied again (INSERT OR IGNORE)."""
    for t in _USER_TABLES:
        if t in (names := await _tables(db)) and t + _OLD not in names:
            if "user_id" not in await _cols(db, t):
                async with db.execute(f"PRAGMA index_list({t})") as cur:
                    idx = [r["name"] for r in await cur.fetchall() if r["origin"] == "c"]
                for i in idx:
                    await db.execute(f"DROP INDEX {i}")
                await db.execute(f"ALTER TABLE {t} RENAME TO {t}{_OLD}")
    await db.commit()
    await db.executescript(SCHEMA)
    await db.execute(
        "INSERT OR IGNORE INTO users (id, created_at) VALUES (?, ?)", (OWNER_ID, _now())
    )
    for o in sorted(n for n in await _tables(db) if n.endswith(_OLD)):
        t = o.removesuffix(_OLD)
        common = sorted((await _cols(db, o) & await _cols(db, t)) - {"user_id"})
        cols, val = ", ".join(common), _COPY_VALUE_SQL.get(t, f"'{OWNER_ID}'")
        await db.execute(
            f"INSERT OR IGNORE INTO {t} ({cols}, user_id) SELECT {cols}, {val} FROM {o}"
        )
        await db.execute(f"DROP TABLE {o}")
    if "bot_chat" in await _tables(db):  # one owner chat: the private chat id is the sender id
        async with db.execute("SELECT chat_id FROM bot_chat WHERE id = 1") as cur:
            row = await cur.fetchone()
        if row is not None:
            await db.execute(
                "UPDATE users SET bot_chat_id=COALESCE(bot_chat_id, ?), "
                "tg_user_id=COALESCE(tg_user_id, ?) WHERE id=?", (row[0], row[0], OWNER_ID),
            )  # fmt: skip
        await db.execute("DROP TABLE bot_chat")
    async with db.execute("PRAGMA user_version") as cur:
        row = await cur.fetchone()
    if row is not None and row[0] >= 1:  # the old marker of "chat rules seeded from env"
        await db.execute(
            "INSERT OR IGNORE INTO prefs (user_id, key, value) VALUES (?, 'rules_seeded', '1')",
            (OWNER_ID,),
        )
    # F33: the language counts as chosen by hand only with its 'lang_manual' mark; an older 'lang'
    # row (an unmarked one) could be a default, so it goes and the language is detected again
    await db.execute(
        "DELETE FROM prefs WHERE key='lang' AND user_id NOT IN "
        "(SELECT user_id FROM prefs WHERE key='lang_manual')"
    )
    if "reader_langs" not in await _cols(db, "users"):  # F33
        await db.execute("ALTER TABLE users ADD COLUMN reader_langs TEXT")
    if "act" not in await _cols(db, "items"):  # a database made before the short act label
        await db.execute("ALTER TABLE items ADD COLUMN act TEXT")
    chain_cols = (("chain_id", "TEXT"), ("chain_step", "INTEGER"), ("handed_from_agent", "TEXT"))
    for col, kind in chain_cols:
        if col not in await _cols(db, "items"):  # a database made before F23
            await db.execute(f"ALTER TABLE items ADD COLUMN {col} {kind}")
    if "privacy_mode" not in await _cols(db, "users"):  # a database made before F27
        await db.execute("ALTER TABLE users ADD COLUMN privacy_mode TEXT DEFAULT 'all_except'")
    # F27: chat_rules -> privacy_rules (blocklist -> deny, allowlist -> allow), once; the old
    # table stays empty from then on. Usernames ("@team") are kept as they are in ref.
    await db.execute(
        "INSERT OR IGNORE INTO privacy_rules (user_id, kind, ref, tg_id, effect, title) "
        "SELECT user_id, 'chat', chat_id, CASE WHEN ltrim(chat_id, '-') != '' AND "
        "ltrim(chat_id, '-') NOT GLOB '*[^0-9]*' THEN CAST(chat_id AS INTEGER) END, "
        "CASE rule WHEN 'block' THEN 'deny' ELSE 'allow' END, title FROM chat_rules"
    )
    await db.execute("DELETE FROM chat_rules")
    # CP4: the errands list screen is the spec's `compact` view (was the internal 'items')
    await db.execute(
        "UPDATE agents SET display_mode='compact' WHERE user_id=? AND display_mode='items'",
        (OWNER_ID,),
    )
    await db.commit()


def _now() -> str:
    return datetime.now(UTC).isoformat()


async def open_db(path: Path | str) -> aiosqlite.Connection:
    """Open the database (``:memory:`` allowed), migrate an old one, ensure the schema."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row
    old = "users" not in await _tables(db) and "cards" in await _tables(db)
    if old and str(path) != ":memory:":  # one line of insurance before the rebuild
        shutil.copy2(path, f"{path}.pre-f25")
    await _migrate(db)
    return db


async def purge_texts(db: UserDb, cutoff: datetime) -> None:
    """INV-5: text the agent wrote (card, receipt, errand, promise) lives NOD_TEXT_RETENTION_HOURS.

    Rows are deleted, not blanked: nothing reads them after the window. Cards still in work and
    errands/promises still open are kept (crash recovery, NF-4): they are live, not history.
    """
    c = cutoff.astimezone(UTC).isoformat()  # UTC ISO strings sort in time order
    await db.execute(
        "DELETE FROM cards WHERE user_id=? AND status NOT IN "
        "('thinking','pending','approved','executing') AND COALESCE(finished_at, created_at) < ?",
        (db.uid, c),
    )  # fmt: skip
    await db.execute("DELETE FROM receipts WHERE user_id=? AND at < ?", (db.uid, c))
    await db.execute(
        "DELETE FROM group_digests WHERE user_id=? AND period_start < ?", (db.uid, c)
    )  # F28: the summary lives 48 h from the window it covers
    await db.execute(
        "DELETE FROM errands WHERE user_id=? AND item_id IN (SELECT id FROM items WHERE "
        "user_id=? AND state='done' AND updated_at < ?)",
        (db.uid, db.uid, c),
    )  # fmt: skip
    await db.execute(
        "DELETE FROM items WHERE user_id=? AND updated_at < ? AND (state='done' OR id LIKE 'gd-%')",
        (db.uid, c),
    )  # F28: a group digest note (id gd-<chat>) lives 48 h even if nobody tapped it
    await db.execute(
        "DELETE FROM promises WHERE user_id=? AND state IN ('done','dismissed') AND due_at < ?",
        (db.uid, c),
    )
    await db.commit()
