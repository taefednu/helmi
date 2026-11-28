"""Users of the process (F25, INV-10): one ``Hub`` per user, found by what the caller holds.

The registry is the only code that looks across users: pairing codes (a pair exists before the
glasses know whose they are), tokens, phone sessions, MCP keys and the Telegram id -> user map.
Everything else works through a Hub, whose stores are bound to one ``user_id``.
"""

import asyncio
import hashlib
import hmac
import logging
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import aiosqlite
from ulid import ULID

from nod.db import OWNER_ID
from nod.settings import Settings

if TYPE_CHECKING:
    from nod.gateway import Hub

log = logging.getLogger(__name__)

_ISSUED = ""  # pairs.token after the one-time handout


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def sha256_hex(secret: str) -> str:
    """Links, sessions and MCP keys are stored only as this hash."""
    return hashlib.sha256(secret.encode()).hexdigest()


def user_session_path(base: Path, uid: str) -> Path:
    return base.with_name(f"{uid}.session")


def user_google_path(base: Path, uid: str) -> Path:
    return base.with_name(f"google_token_{uid}.json")


@dataclass(frozen=True)
class UserRow:
    id: str
    tg_user_id: int | None
    bot_chat_id: int | None
    pending: bool


def _row(r: aiosqlite.Row) -> UserRow:
    return UserRow(r["id"], r["tg_user_id"], r["bot_chat_id"], bool(r["pending"]))


class Users:
    def __init__(
        self,
        conn: aiosqlite.Connection,
        settings: Settings,
        now: Callable[[], datetime],
        make_hub: "Callable[[str], Awaitable[Hub]]",
    ) -> None:
        self._conn, self._s, self._now, self._make = conn, settings, now, make_hub
        self._hubs: dict[str, Hub] = {}
        self._lock = asyncio.Lock()
        self._plugin_day: tuple[date, int] = (date.min, 0)

    # ── hubs ─────────────────────────────────────────────────────────────
    async def hub(self, user_id: str) -> "Hub | None":
        """The user's hub, built on first use. None: no such user or not signed in yet."""
        if (h := self._hubs.get(user_id)) is not None:
            return h
        async with self._lock:
            if (h := self._hubs.get(user_id)) is not None:
                return h
            if (
                await self.get(user_id) is None
            ):  # a pending user has a hub: the sign-in page needs it
                return None
            self._hubs[user_id] = h = await self._make(user_id)
            return h

    @property
    def hubs(self) -> "list[Hub]":
        return list(self._hubs.values())

    async def start(self) -> None:
        """Every signed-in user gets a hub; one that fails to start does not stop the others."""
        for u in await self.all():
            if u.pending:
                continue
            try:
                await self.hub(u.id)
            except Exception as e:
                log.error("user %s did not start: %s", u.id, type(e).__name__)

    async def close(self) -> None:
        for h in self.hubs:
            await h.close()

    # ── users table ──────────────────────────────────────────────────────
    async def all(self) -> list[UserRow]:
        async with self._conn.execute(
            "SELECT id, tg_user_id, bot_chat_id, pending FROM users ORDER BY created_at, id"
        ) as cur:
            return [_row(r) for r in await cur.fetchall()]

    async def get(self, user_id: str) -> UserRow | None:
        async with self._conn.execute(
            "SELECT id, tg_user_id, bot_chat_id, pending FROM users WHERE id=?", (user_id,)
        ) as cur:
            r = await cur.fetchone()
        return None if r is None else _row(r)

    async def by_tg_user(self, tg_user_id: int) -> UserRow | None:
        async with self._conn.execute(
            "SELECT id, tg_user_id, bot_chat_id, pending FROM users WHERE tg_user_id=?",
            (tg_user_id,),
        ) as cur:
            r = await cur.fetchone()
        return None if r is None else _row(r)

    async def create_pending(self, tg_user_id: int | None, bot_chat_id: int | None) -> str:
        """A user who wrote to the bot but has not signed in with Telegram yet; only the Telegram
        account with this id may sign in as them. No id (the Even plugin): whoever signs in."""
        uid = "u" + str(ULID()).lower()[-10:]
        await self._conn.execute(
            # a tester reads nothing until onboarding step 2 says what (F27: trust first)
            "INSERT INTO users (id, tg_user_id, bot_chat_id, created_at, pending, privacy_mode) "
            "VALUES (?, ?, ?, ?, 1, 'only_selected')",
            (uid, tg_user_id, bot_chat_id, _ts(self._now())),
        )
        await self._conn.commit()
        return uid

    async def new_today(self) -> int:
        """Users created on today's local date (the bot's daily signup limit); plugin waiting users
        (no Telegram id yet) are not counted, they have their own limit."""
        async with self._conn.execute(
            "SELECT COUNT(*) FROM users WHERE created_at >= ? AND id != ? "
            "AND NOT (pending=1 AND tg_user_id IS NULL)",  # plugin waiting users: their own limit
            (_ts(self._now().replace(hour=0, minute=0, second=0, microsecond=0)), OWNER_ID),
        ) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def spent_today(self) -> int:
        """Model tokens all users together spent today (the shared daily ceiling)."""
        async with self._conn.execute(
            "SELECT COALESCE(SUM(tokens), 0) FROM spend WHERE day=?",
            (self._now().date().isoformat(),),
        ) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def spend_limit(self, user_id: str) -> int | None:
        """The user's own daily token limit, None = the default of the settings."""
        async with self._conn.execute(
            "SELECT spend_limit_tokens_day FROM users WHERE id=?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None or row[0] is None else int(row[0])

    async def set_bot_chat(self, user_id: str, chat_id: int) -> None:
        await self._conn.execute("UPDATE users SET bot_chat_id=? WHERE id=?", (chat_id, user_id))
        await self._conn.commit()

    async def claim_tg_user(self, user_id: str, tg_user_id: int) -> bool:
        """The account that signed in is the user's: its Telegram id is stored once. False: the
        user is bound to another account, or this account already belongs to another user."""
        u = await self.get(user_id)
        if u is None:
            return False
        if u.tg_user_id is not None:
            if u.tg_user_id != tg_user_id:
                return False
            await self._conn.execute("UPDATE users SET pending=0 WHERE id=?", (user_id,))
            await self._conn.commit()
            return True
        other = await self.by_tg_user(tg_user_id)
        bot_chat = None
        if other is not None and other.id != user_id:
            if not (other.pending and u.pending):
                return False
            # the account wrote /start to the bot before it signed in from the plugin: that
            # waiting user is the same person; its bot chat moves here, the duplicate goes
            bot_chat = other.bot_chat_id
            await self.discard(other.id)
        await self._conn.execute(
            "UPDATE users SET tg_user_id=?, pending=0, bot_chat_id=COALESCE(?, bot_chat_id) "
            "WHERE id=?",
            (tg_user_id, bot_chat, user_id),
        )
        await self._conn.commit()
        return True

    async def issue_token(self, user_id: str) -> str:
        """A glasses token for this user (the one pair_confirm hands out), made without a pair."""
        token = secrets.token_urlsafe(32)
        await self._conn.execute(
            "INSERT INTO tokens (token, user_id, created_at) VALUES (?,?,?)",
            (token, user_id, _ts(self._now())),
        )
        await self._conn.commit()
        return token

    async def merge_plugin_user(self, user_id: str, tg_user_id: int) -> str | None:
        """The plugin signed in with an account that already has a user: its token(s) become that
        user's and the waiting duplicate is erased with everything it owns. Returns the existing
        user's id; None: not a plugin-born waiting user, or the account has no signed-in user."""
        u, other = await self.get(user_id), await self.by_tg_user(tg_user_id)
        if u is None or not u.pending or u.tg_user_id is not None:
            return None
        if other is None or other.pending or other.id == user_id:
            return None
        await self._conn.execute("UPDATE tokens SET user_id=? WHERE user_id=?", (other.id, user_id))
        await self._erase(user_id)
        return other.id

    async def _erase(self, user_id: str) -> "Hub | None":
        """The user row and every row that has a user_id of this user; returns their hub, which the
        caller closes."""
        db = self._conn
        async with db.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
            tables = [r["name"] for r in await cur.fetchall()]
        for tb in tables:
            if tb == "spend":  # the daily ceiling counts what was spent, whoever is gone now
                continue
            async with db.execute(f'PRAGMA table_info("{tb}")') as cur:
                cols = {r["name"] for r in await cur.fetchall()}
            if "user_id" in cols:
                await db.execute(f'DELETE FROM "{tb}" WHERE user_id=?', (user_id,))
        await db.execute("DELETE FROM users WHERE id=?", (user_id,))
        await db.commit()
        return self._hubs.pop(user_id, None)

    def erase_files(self, user_id: str) -> None:
        """The user's Telegram session (and journal) and Google token: deleted, never read."""
        sess = user_session_path(self._s.telegram_session_path, user_id)
        for f in (
            sess,
            sess.with_name(sess.name + "-journal"),
            user_google_path(self._s.google_token_path, user_id),
        ):
            f.unlink(missing_ok=True)

    async def discard(self, user_id: str) -> None:
        """Erase a user for good: rows, hub (its sockets get "unauthorized"), files."""
        if (h := await self._erase(user_id)) is not None:
            await h.close_clients(unauthorized=True)
            await h.close()
            await h.link.close()
        self.erase_files(user_id)

    async def purge_stale_plugin_users(self) -> int:
        """Plugin-born waiting users (no Telegram id) that did not finish signing in within the TTL
        go with their tokens, rows, hub and temporary session file. Returns how many."""
        grace = self._s.plugin_pending_grace_min
        cutoff = _ts(self._now() - timedelta(minutes=self._s.plugin_pending_ttl_min))
        async with self._conn.execute(
            "SELECT id, created_at FROM users WHERE pending=1 AND tg_user_id IS NULL AND id != ? "
            "AND created_at < ?",
            (OWNER_ID, cutoff),
        ) as cur:
            rows = [(r["id"], r["created_at"]) for r in await cur.fetchall()]
        spared = _ts(self._now() - timedelta(minutes=self._s.plugin_pending_ttl_min + grace))
        n = 0
        for uid, created in rows:
            async with self._lock:  # not while hub() builds one, not mid-sign-in
                if (
                    (h := self._hubs.get(uid)) is not None
                    and h.link.mid_signin
                    and created > spared
                ):
                    continue
                await self.discard(uid)
                n += 1
        return n

    def take_plugin_signin(self) -> bool:
        """One more plugin sign-in today? Counted here, not in the table: a purged waiting user
        must not give its place back. ponytail: forgotten on restart, the per-minute limit holds."""
        day = self._now().date()
        if self._plugin_day[0] != day:
            self._plugin_day = (day, 0)
        cap = self._s.plugin_signins_per_day
        cap = self._s.new_users_per_day if cap is None else cap
        if cap > 0 and self._plugin_day[1] >= cap:
            return False
        self._plugin_day = (day, self._plugin_day[1] + 1)
        return True

    async def authorize(self, user_id: str, card_id: str) -> bool:
        """INV-10c: may this user act on this card? Every action that arrives with a user id of
        its own (a bot button) asks here before anything is done; a card of another user, a
        card that does not exist and a user that does not exist all answer False."""
        async with self._conn.execute(
            "SELECT 1 FROM cards WHERE user_id=? AND id=?", (user_id, card_id)
        ) as cur:
            return await cur.fetchone() is not None

    # ── credentials -> hub ───────────────────────────────────────────────
    async def hub_for_token(self, token: str | None) -> "Hub | None":
        """Glasses token -> its user's hub. mock/replay is the one-user demo: the owner's hub."""
        if self._s.mode != "live":
            return await self.hub(OWNER_ID)
        if not token:
            return None
        async with self._conn.execute(
            "SELECT token, user_id FROM tokens WHERE token=?", (token,)
        ) as cur:
            row = await cur.fetchone()
        if row is None or not hmac.compare_digest(row["token"], token):
            return None
        return await self.hub(row["user_id"])

    async def issue_link(self, user_id: str) -> str:
        """One-time phone sign-in link of this user (the bot sends it to a new one)."""
        now = self._now()
        await self._conn.execute("DELETE FROM phone_links WHERE expires_at <= ?", (_ts(now),))
        token = secrets.token_urlsafe(32)
        exp = now + timedelta(minutes=self._s.phone_link_ttl_minutes)
        await self._conn.execute(
            "INSERT INTO phone_links (hash, expires_at, user_id) VALUES (?, ?, ?)",
            (sha256_hex(token), _ts(exp), user_id),
        )
        await self._conn.commit()
        return token

    async def peek_link(self, token: str) -> str | None:
        """Whose a live link is, without using it up (the confirm page names the account)."""
        async with self._conn.execute(
            "SELECT user_id FROM phone_links WHERE hash=? AND expires_at > ?",
            (sha256_hex(token), _ts(self._now())),
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else row["user_id"]

    async def redeem_link(self, token: str) -> str | None:
        """Single use: the row is deleted by the same statement that checks it. Returns the
        session secret; the session belongs to the user the link was made for."""
        now = self._now()
        h = sha256_hex(token)
        async with self._conn.execute(
            "SELECT user_id FROM phone_links WHERE hash=? AND expires_at > ?", (h, _ts(now))
        ) as cur:
            row = await cur.fetchone()
        cur2 = await self._conn.execute(
            "DELETE FROM phone_links WHERE hash = ? AND expires_at > ?", (h, _ts(now))
        )
        await self._conn.commit()
        if row is None or cur2.rowcount != 1:
            return None
        session = secrets.token_urlsafe(32)
        exp = now + timedelta(days=self._s.phone_session_days)
        await self._conn.execute("DELETE FROM phone_sessions WHERE expires_at <= ?", (_ts(now),))
        await self._conn.execute(
            "INSERT INTO phone_sessions (hash, expires_at, user_id) VALUES (?, ?, ?)",
            (sha256_hex(session), _ts(exp), row["user_id"]),
        )
        await self._conn.commit()
        return session

    async def hub_for_session(self, cookie: str | None) -> "Hub | None":
        """Phone session cookie -> its user's hub (None: no session, expired, user not ready)."""
        if not cookie:
            return None
        h = sha256_hex(cookie)
        async with self._conn.execute(
            "SELECT hash, user_id FROM phone_sessions WHERE hash = ? AND expires_at > ?",
            (h, _ts(self._now())),
        ) as cur:
            row = await cur.fetchone()
        # lookup by the hash of a random secret; the final check is constant-time
        if row is None or not secrets.compare_digest(row["hash"], h):
            return None
        return await self.hub(row["user_id"])

    async def user_of_mcp_key(self, h: str) -> str | None:
        async with self._conn.execute(
            "SELECT user_id FROM mcp_keys WHERE hash=? AND revoked_at IS NULL", (h,)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else str(row["user_id"])

    # ── pairing of glasses (the code is made before the glasses have a user) ──
    async def pair_start(self, client: str) -> dict[str, str] | None:
        """Anyone can call this, so live unpaired codes are capped per client address by evicting
        that address's oldest (other clients' codes are never touched), and over all clients by
        ``pair_max_live_codes_total`` (None -> 503)."""
        db = self._conn
        await db.execute("DELETE FROM pairs WHERE expires_at <= ?", (_ts(self._now()),))
        await db.commit()
        mine = [r for r in await self._live_pairs() if r["client"] == client]
        live = sorted(mine, key=lambda r: (r["expires_at"], r["id"]))
        for r in live[: max(0, len(live) - self._s.pair_max_live_codes + 1)]:
            await db.execute("DELETE FROM pairs WHERE id=?", (r["id"],))
        await db.commit()
        if len(await self._live_pairs()) >= self._s.pair_max_live_codes_total:
            return None
        async with db.execute("SELECT code FROM pairs WHERE token IS NULL") as cur:
            taken = {r["code"] for r in await cur.fetchall()}
        code = f"{secrets.randbelow(10**6):06d}"
        while code in taken:
            code = f"{secrets.randbelow(10**6):06d}"
        pid = str(ULID())
        exp = self._now() + timedelta(minutes=self._s.pair_code_ttl_minutes)
        await db.execute(
            "INSERT INTO pairs (id, code, expires_at, client) VALUES (?,?,?,?)",
            (pid, code, _ts(exp), client),
        )
        await db.commit()
        return {"pair_id": pid, "code": code}

    async def _live_pairs(self) -> list[aiosqlite.Row]:
        async with self._conn.execute("SELECT * FROM pairs WHERE token IS NULL") as cur:
            rows = await cur.fetchall()
        now = self._now()
        return [r for r in rows if datetime.fromisoformat(r["expires_at"]) > now]

    async def pair_confirm(self, user_id: str, code: str) -> bool:
        """The user's own phone page confirms the code: the glasses become that user's. Wrong
        guesses count against every live code; a code dies after ``pair_max_fails``."""
        db = self._conn
        live = await self._live_pairs()
        hit = next(
            (
                r
                for r in live
                if r["fails"] < self._s.pair_max_fails and hmac.compare_digest(r["code"], code)
            ),
            None,
        )
        if hit is None:
            for r in live:
                await db.execute("UPDATE pairs SET fails=fails+1 WHERE id=?", (r["id"],))
            await db.commit()
            return False
        token = secrets.token_urlsafe(32)
        await db.execute(
            "UPDATE pairs SET token=?, user_id=? WHERE id=?", (token, user_id, hit["id"])
        )
        await db.execute(
            "INSERT INTO tokens (token, user_id, created_at) VALUES (?,?,?)",
            (token, user_id, _ts(self._now())),
        )
        await db.commit()
        return True

    async def pair_status(self, pair_id: str) -> dict[str, str] | None:
        db = self._conn
        async with db.execute("SELECT * FROM pairs WHERE id=?", (pair_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        spent = row["fails"] >= self._s.pair_max_fails
        if datetime.fromisoformat(row["expires_at"]) <= self._now() or spent:
            return None
        if row["token"] is None:
            return {"status": "waiting"}
        if row["token"] == _ISSUED:  # the token was already handed out
            return None
        # one-time: erase it here (it stays in `tokens`); '' keeps the row from reading as waiting
        await db.execute("UPDATE pairs SET token=? WHERE id=?", (_ISSUED, pair_id))
        await db.commit()
        return {"status": "paired", "token": row["token"]}
