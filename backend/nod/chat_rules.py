"""What Helmi may read (F16-2, F27): the ``privacy_rules`` table and ``users.privacy_mode``.

``permits`` is THE gate of every incoming message (``LiveIngest.on_message``, first line): it
works on memory only (mode, rules, a short-lived list of the Telegram folders), so a refused chat
costs no AI call, no DB row and no log line (INV-6, F27-2). A change made on the phone updates
the memory at once and applies to the next message (F27-1).

The chat rules are also projected onto ``settings.chat_blocklist`` / ``group_allowlist`` (the
settings object is shared), which keeps every older reader of those lists in step. The
allowlist from the settings only seeds the table once; its blocklist is enforced on every start
and cannot be lifted from the phone.
Decision: ``deny`` beats everything in every mode (a stopped chat stays stopped).
"""

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from nod.adapters.tg_client import Folder
from nod.chat_policy import ChatInfo, IsArchived, _listed, _norm  # pyright: ignore[reportPrivateUsage]
from nod.db import OWNER_ID, UserDb
from nod.settings import Settings

log = logging.getLogger(__name__)

Rule = Literal["block", "allow"]
Mode = Literal["all", "all_except", "only_selected", "helmi_folder"]
MODES: tuple[Mode, ...] = ("all", "all_except", "only_selected", "helmi_folder")
Effect = Literal["allow", "deny"]
HELMI_FOLDER = "helmi"  # the Telegram folder of the «Helmi folder» mode (compared case-folded)
FOLDERS_TTL = 30.0  # seconds a fetched folder list is trusted; a mode/rules change drops it
# ponytail: a Telegram folder renamed or filled in Telegram shows up within FOLDERS_TTL
DEFAULT_MODE: Mode = "all_except"  # what a user without a choice had before F27

FoldersFn = Callable[[], Awaitable[list[Folder]]]


@dataclass(frozen=True)
class PrivacyRule:
    kind: Literal["folder", "chat"]
    ref: str  # folder id, or the chat key (marked id / @username)
    effect: Effect
    title: str


def keys_of(chat_id: str, usernames: tuple[str, ...] = ()) -> set[str]:
    """Every key a rule for this dialog may be stored under, as ``chat_policy._listed`` matches:
    the marked id, the unmarked id and the usernames (normalised)."""
    keys = {_norm(chat_id), *(_norm(u) for u in usernames)}
    if chat_id.startswith("-100"):
        keys.add(chat_id[4:])
    if chat_id.startswith("-"):
        keys.add(chat_id[1:])
    return keys


def _tg_id(ref: str) -> int | None:
    return int(ref) if ref.lstrip("-").isdigit() else None


class ChatRules:
    def __init__(
        self, db: UserDb, settings: Settings, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._db, self._s, self._clock = db, settings, clock
        self._env_block = list(settings.chat_blocklist)  # settings win: always blocked
        self.folders: FoldersFn | None = None  # set when Telegram is connected
        self._mode: Mode = DEFAULT_MODE
        self._rules: list[PrivacyRule] = []
        self._folder_cache: tuple[float, list[Folder]] | None = None

    @property
    def mode(self) -> Mode:
        return self._mode

    @property
    def rules(self) -> list[PrivacyRule]:
        return list(self._rules)

    async def seed(self) -> None:
        """First start only: the settings' entries become rows (the owner's lists; another user
        starts empty). Later the table rules."""
        async with self._db.execute(
            "SELECT 1 FROM prefs WHERE user_id=? AND key='rules_seeded'", (self._db.uid,)
        ) as cur:
            seeded = await cur.fetchone() is not None
        if not seeded:
            seeds: tuple[tuple[Effect, list[str]], ...] = (
                ("deny", self._s.chat_blocklist),
                ("allow", self._s.group_allowlist),
            )
            for effect, entries in seeds:
                for e in entries if self._db.uid == OWNER_ID else []:
                    await self._db.execute(
                        "INSERT OR IGNORE INTO privacy_rules (user_id, kind, ref, tg_id, effect, "
                        "title) VALUES (?, 'chat', ?, ?, ?, ?)",
                        (self._db.uid, e, _tg_id(e), effect, e),
                    )
            await self._db.execute(
                "INSERT OR IGNORE INTO prefs (user_id, key, value) VALUES (?, 'rules_seeded', '1')",
                (self._db.uid,),
            )
            await self._db.commit()
        await self._refresh()

    async def all(self) -> dict[str, Rule]:
        """Chat rules by chat key (+ the settings' blocklist): the older phone page's view."""
        out: dict[str, Rule] = {
            r.ref: "block" if r.effect == "deny" else "allow"
            for r in self._rules
            if r.kind == "chat"
        }
        out.update({e: "block" for e in self._env_block})
        return out

    async def _stored_keys(self, chat_id: str, usernames: tuple[str, ...]) -> list[str]:
        keys = keys_of(chat_id, usernames)
        return [r.ref for r in self._rules if r.kind == "chat" and _norm(r.ref) in keys]

    async def set(
        self, chat_id: str, rule: Rule, title: str, usernames: tuple[str, ...] = ()
    ) -> None:
        for k in await self._stored_keys(chat_id, usernames):  # no stale twin under another key
            await self._drop(k)
        await self._put(PrivacyRule("chat", chat_id, "deny" if rule == "block" else "allow", title))
        await self._db.commit()
        await self._refresh()

    async def clear(self, chat_id: str, usernames: tuple[str, ...] = ()) -> None:
        """Drops the rule under every key of the dialog (id as marked, unmarked, usernames)."""
        for k in await self._stored_keys(chat_id, usernames):
            await self._drop(k)
        await self._db.commit()
        await self._refresh()

    async def set_privacy(self, mode: Mode, rules: list[PrivacyRule]) -> None:
        """POST /privacy: the whole choice at once (the settings' blocklist stays enforced)."""
        await self._db.execute("DELETE FROM privacy_rules WHERE user_id=?", (self._db.uid,))
        for r in rules:
            await self._put(r)
        await self._db.set_privacy_mode(mode)
        await self._db.commit()
        await self._refresh()

    async def allow_folder(self, folder_id: int, title: str) -> None:
        """An agent's zone was set to this folder: the choice is also the consent to read it
        (decision 29.11), shown in «Privacy» like any rule. A deny the user set stays."""
        if any(r.kind == "folder" and r.ref == str(folder_id) for r in self._rules):
            return
        await self._put(PrivacyRule("folder", str(folder_id), "allow", title))
        await self._db.commit()
        await self._refresh()

    async def _put(self, r: PrivacyRule) -> None:
        await self._db.execute(
            "INSERT INTO privacy_rules (user_id, kind, ref, tg_id, effect, title) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(user_id, kind, ref) DO UPDATE SET "
            "effect=excluded.effect, title=excluded.title",
            (self._db.uid, r.kind, r.ref, _tg_id(r.ref), r.effect, r.title),
        )

    async def _drop(self, chat_id: str) -> None:
        await self._db.execute(
            "DELETE FROM privacy_rules WHERE user_id=? AND kind='chat' AND ref=?",
            (self._db.uid, chat_id),
        )

    async def _refresh(self) -> None:
        mode = await self._db.privacy_mode()
        self._mode = mode if mode in MODES else DEFAULT_MODE
        async with self._db.execute(
            "SELECT kind, ref, effect, title FROM privacy_rules WHERE user_id=? ORDER BY id",
            (self._db.uid,),
        ) as cur:
            self._rules = [
                PrivacyRule(r["kind"], r["ref"], r["effect"], r["title"])
                for r in await cur.fetchall()
            ]
        self._folder_cache = None
        chats = await self.all()
        self._s.chat_blocklist = [c for c, r in chats.items() if r == "block"]
        self._s.group_allowlist = [c for c, r in chats.items() if r == "allow"]

    # ── the gate ─────────────────────────────────────────────────────────
    async def folder_list(self) -> list[Folder] | None:
        """The user's folders, cached; None when Telegram cannot say (then no folder rule can be
        told to hold, and the caller refuses)."""
        now = self._clock()
        if self._folder_cache is not None and now - self._folder_cache[0] < FOLDERS_TTL:
            return self._folder_cache[1]
        if self.folders is None:
            return None
        try:
            got = await self.folders()
        except Exception as e:  # keep the last good list rather than reading blind
            log.error("folders not fetched: %s", type(e).__name__)
            return self._folder_cache[1] if self._folder_cache else None
        self._folder_cache = (now, got)
        return got

    async def folders_of(self, chat: ChatInfo) -> frozenset[int]:
        """Ids of the user's folders that hold this chat (empty when Telegram cannot say)."""
        return frozenset(f.id for f in await self.folder_list() or [] if f.has(chat))

    async def permits(self, chat: ChatInfo, is_archived: IsArchived) -> bool:
        """May Helmi read this chat? Channels, bots, service and Saved Messages: never. A deny
        (chat or folder) beats all. Then the mode: ``all`` / ``all_except`` read private chats,
        ``only_selected`` only what an allow rule names, ``helmi_folder`` only the folder
        "Helmi". A group is read only when an allow rule (chat or folder) names it. The archive
        is asked last, on every call."""
        if chat.is_self or chat.kind in ("bot", "channel", "service"):
            return False
        if _listed(chat, self._s.chat_blocklist):
            return False
        allow = _listed(chat, self._s.group_allowlist)
        folder_rules = [r for r in self._rules if r.kind == "folder"]
        if folder_rules or self._mode == "helmi_folder":
            folders = await self.folder_list()
            if folders is None:
                return False
            by_id = {str(f.id): f for f in folders}
            for r in folder_rules:
                f = by_id.get(r.ref)
                if f is not None and f.has(chat):
                    if r.effect == "deny":
                        return False
                    allow = True
            if self._mode == "helmi_folder":
                allow = any(f.title.casefold() == HELMI_FOLDER and f.has(chat) for f in folders)
        if self._mode in ("all", "all_except"):
            ok = allow or chat.kind == "private"
        else:
            ok = allow
        return ok and not await is_archived()

    def explicit(self, chat: ChatInfo) -> bool:
        """F28-4: did the user pick this chat by hand (a chat rule or the settings list), not
        only through a folder? A group over the member limit is read only then."""
        keys = keys_of(str(chat.marked_id), chat.usernames)
        return _listed(chat, self._s.group_allowlist) or any(
            r.kind == "chat" and r.effect == "allow" and _norm(r.ref) in keys for r in self._rules
        )

    # ── counters (F27-4): only for chats that pass ``permits`` ───────────
    async def count(self, chat_id: str, title: str, day: str, at: str) -> None:
        await self._db.execute(
            "INSERT INTO read_counters (user_id, chat_id, day, count, last_at, title) "
            "VALUES (?,?,?,1,?,?) ON CONFLICT(user_id, chat_id, day) DO UPDATE SET "
            "count=count+1, last_at=excluded.last_at, title=excluded.title",
            (self._db.uid, chat_id, day, at, title),
        )
        await self._db.commit()

    async def seen(self, day: str) -> list[tuple[str, str, int, bool]]:
        """(chat id, title, count, readable) for the day: the chats that were read, then every
        chat or folder the user switched off ("not read · 0")."""
        async with self._db.execute(
            "SELECT chat_id, title, count FROM read_counters WHERE user_id=? AND day=? "
            "ORDER BY count DESC, chat_id",
            (self._db.uid, day),
        ) as cur:
            counted = [(r["chat_id"], r["title"], r["count"]) for r in await cur.fetchall()]
        off = [r for r in self._rules if r.effect == "deny"]
        denied = {_norm(r.ref) for r in off if r.kind == "chat"}
        out: list[tuple[str, str, int, bool]] = []
        listed: set[str] = set()
        for cid, title, n in counted:
            gone = bool(keys_of(cid) & (denied | {_norm(e) for e in self._env_block}))
            out.append((cid, title, 0 if gone else n, not gone))
            listed.add(cid)
        for r in off:
            key = r.ref if r.kind == "chat" else f"folder:{r.ref}"
            if key not in listed:
                out.append((key, r.title or r.ref, 0, False))
                listed.add(key)
        return out
