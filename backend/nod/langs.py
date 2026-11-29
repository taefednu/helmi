"""F33 languages of one user: who reads what (reader_langs), and the language of each chat.

Only language codes are stored, never a text (INV-5). The code decides, the model executes.
"""

import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal

from nod.agent.lang import LangCtx, detect_lang
from nod.db import UserDb
from nod.settings import Settings


def ui_lang_of(code: str | None) -> Literal["en", "ru"]:
    """A language code ("ru", "ru-RU", "uk") -> a supported interface language; the rest is en."""
    return "ru" if (code or "").lower().replace("_", "-").split("-")[0] == "ru" else "en"


def accept_lang(header: str | None) -> Literal["en", "ru"] | None:
    """The first language of an ``Accept-Language`` header; None when the browser sent none."""
    first = (header or "").split(",")[0].split(";")[0].strip()
    return ui_lang_of(first) if first and first != "*" else None


OWN_LANGS_DAYS = 7  # the languages of the user's own outgoing messages count this long


class LangStore:
    def __init__(self, db: UserDb, settings: Settings) -> None:
        self._db, self._s = db, settings

    async def reader_langs(self, now: datetime) -> frozenset[str]:
        """NULL in the database = automatic: ``ui_lang`` plus what the user wrote in during the
        last 7 days. A list the user chose on the phone stands; learning never changes it."""
        raw = await self._db.reader_langs()
        if raw is not None:
            return frozenset(json.loads(raw)) | {self._s.ui_lang}
        since = (now - timedelta(days=OWN_LANGS_DAYS)).astimezone(UTC).isoformat()
        async with self._db.execute(
            "SELECT lang FROM own_langs WHERE user_id=? AND last_at >= ?", (self._db.uid, since)
        ) as cur:
            return frozenset({self._s.ui_lang, *(r["lang"] for r in await cur.fetchall())})

    async def chosen(self) -> list[str] | None:
        """What the phone shows: the explicit list, None while it is automatic."""
        raw = await self._db.reader_langs()
        return None if raw is None else list(json.loads(raw))

    async def set_chosen(self, langs: Sequence[str] | None) -> None:
        await self._db.set_reader_langs(None if langs is None else json.dumps(sorted(set(langs))))

    async def observe_own(self, text: str, now: datetime) -> None:
        """A message the user wrote: remember its language code (the text is not kept)."""
        if (code := detect_lang(text)) is None:
            return
        await self._db.execute(
            "INSERT INTO own_langs (user_id, lang, last_at) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, lang) DO UPDATE SET last_at=excluded.last_at",
            (self._db.uid, code, now.astimezone(UTC).isoformat()),
        )
        await self._db.commit()

    async def thread_lang(self, chat_id: str) -> str | None:
        async with self._db.execute(
            "SELECT thread_lang FROM chats WHERE user_id=? AND chat_id=?", (self._db.uid, chat_id)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else row["thread_lang"]

    async def forget_chat(self, chat_id: str) -> None:
        await self._db.execute(
            "DELETE FROM chats WHERE user_id=? AND chat_id=?", (self._db.uid, chat_id)
        )
        await self._db.commit()

    async def ctx(self, chat_id: str, texts: Iterable[str], now: datetime) -> LangCtx:
        """The language context of a run in this chat. The thread language is detected from the
        series; when that gives nothing (an emoji, a number) the cached one stands and is kept."""
        found = detect_lang("\n".join(texts))
        if found is not None:
            await self._db.execute(
                "INSERT INTO chats (user_id, chat_id, thread_lang) VALUES (?, ?, ?) "
                "ON CONFLICT (user_id, chat_id) DO UPDATE SET thread_lang=excluded.thread_lang",
                (self._db.uid, chat_id, found),
            )
            await self._db.commit()
        thread = found or await self.thread_lang(chat_id)
        return LangCtx(self._s.ui_lang, await self.reader_langs(now), thread)

    async def stt_langs(self, now: datetime) -> frozenset[str]:
        return await self.reader_langs(now) | {self._s.ui_lang}
