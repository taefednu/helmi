# ruff: noqa: RUF001  # Cyrillic phrases for the ru interface
"""Errands (F7, F17-1): the base agent "errands" end to end.

Owns the errand -> chat mapping (backend-only table: ids, a title and the agent's own goal
phrase, never a correspondent's text, INV-5), turns agent outcomes into Items and cards, follows
the executor's result and sends nudges after silence (at most N a day). Writes nothing outside:
every message and event is a card the user approves (INV-1). The AI sees nothing while paused
and only chats the chat policy allows (INV-6/7).

Locking: ``start``, ``reword`` and ``tick`` take the chat lock themselves; ``on_reply`` runs under
the lock the caller (LiveIngest._process) already holds.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import aiosqlite
from ulid import ULID

from nod import display
from nod.adapters.tg_client import TgClient
from nod.agent.errands import (
    ITEM_TEXT_MAX,
    LINE_MAX,
    TITLE_MAX,
    ErrandInput,
    ErrandOutcome,
    ErrandsAgent,
)
from nod.agent.inbox import SeriesItem
from nod.agent.lang import LangCtx
from nod.agent.runtime import AgentError
from nod.agent.steps import step_hook
from nod.agent.triage import VoiceRoute
from nod.db import UserDb
from nod.executor import ExecResult
from nod.gateway import Hub
from nod.handoff import CALENDAR, PROMISES, HandoffBlocked
from nod.meetings import Meetings
from nod.promises import WHAT_MAX, Promise, Promises
from nod.schemas import ITEM_WITH_MAX, Action, CalCreateEvent, Card, Item, ItemState
from nod.settings import Settings

log = logging.getLogger(__name__)

WITH_MAX = ITEM_WITH_MAX
OPEN_STATES = ("needs_you", "working", "waiting")
# Phrases the system writes itself (the agent writes the rest); by NOD_LANG like the base agents.
_T: dict[str, dict[str, str]] = {
    "en": {
        "title": "Errand: {n}",
        "was": "You asked: {g}",
        "was_handed": "Inbox handed this over",
        "working": "Working on it…",
        "sent_line": "Wrote at {t}",
        "sent_now": "I wrote to {n} at {t}.",
        "unread_line": ", not read yet",
        "unread_now": " Not read yet.",
        "read_line": ", read",
        "read_now": " Read.",
        "done_line": "Done",
        "silence_line": "No answer yet",
        "remind": "Remind them now?",
        "none": "Couldn't find {n}",
        "many": "Several chats match {n}",
        "failed": "Couldn't work on it ({c})",
        "nudge_hint": "Propose the follow-up; the user's tap on it is the reminder.",
    },
    "ru": {
        "title": "Поручение: {n}",
        "was": "Ты просил: {g}",
        "was_handed": "Входящие передали это дело",
        "working": "Работаю над этим…",
        "sent_line": "Написал в {t}",
        "sent_now": "Я написал им в {t}.",
        "unread_line": ", пока не прочитали",
        "unread_now": " Пока не прочитали.",
        "read_line": ", прочитали",
        "read_now": " Прочитали.",
        "done_line": "Готово",
        "silence_line": "Ответа пока нет",
        "remind": "Напомнить им сейчас?",
        "none": "Не нашёл чат: {n}",
        "many": "Подходит несколько чатов: {n}",
        "failed": "Не получилось ({c})",
        "nudge_hint": "Propose the follow-up; the user's tap on it is the reminder.",
    },
}


class _Paused(Exception):
    """The user paused the agent between the checks and the LLM call."""


@dataclass(frozen=True)
class Errand:
    item_id: str
    chat_id: str
    chat_title: str
    goal: str


class ErrandStore:
    def __init__(self, db: UserDb) -> None:
        self._db = db

    @staticmethod
    def _e(r: aiosqlite.Row) -> Errand:
        return Errand(r["item_id"], r["chat_id"], r["chat_title"], r["goal"])

    async def add(self, e: Errand) -> None:
        await self._db.execute(
            "INSERT OR REPLACE INTO errands (user_id, item_id, chat_id, chat_title, goal) "
            "VALUES (?,?,?,?,?)",
            (self._db.uid, e.item_id, e.chat_id, e.chat_title, e.goal),
        )
        await self._db.commit()

    async def get(self, item_id: str) -> Errand | None:
        async with self._db.execute(
            "SELECT * FROM errands WHERE user_id=? AND item_id=?", (self._db.uid, item_id)
        ) as cur:
            row = await cur.fetchone()
        return None if row is None else self._e(row)

    async def open_for_chat(self, chat_id: str) -> Errand | None:
        marks = ",".join("?" * len(OPEN_STATES))
        sql = (
            "SELECT e.* FROM errands e JOIN items i ON i.id=e.item_id AND i.user_id=e.user_id "
            f"WHERE e.user_id=? AND e.chat_id=? AND i.state IN ({marks}) "
            "ORDER BY i.updated_at DESC LIMIT 1"
        )
        async with self._db.execute(sql, (self._db.uid, chat_id, *OPEN_STATES)) as cur:
            row = await cur.fetchone()
        return None if row is None else self._e(row)

    async def start_waiting(self, item_id: str, now: datetime) -> None:
        await self._db.execute(
            "UPDATE errands SET waiting_since=?, nudged_at=NULL WHERE user_id=? AND item_id=?",
            (now.astimezone(UTC).isoformat(), self._db.uid, item_id),
        )
        await self._db.commit()

    async def mark_nudged(self, item_id: str, now: datetime) -> None:
        await self._db.execute(
            "UPDATE errands SET nudged_at=? WHERE user_id=? AND item_id=?",
            (now.astimezone(UTC).isoformat(), self._db.uid, item_id),
        )
        await self._db.commit()

    async def silent_since(self, before: datetime) -> list[Errand]:
        """Waiting errands whose last message went out before ``before`` and not nudged yet."""
        sql = (
            "SELECT e.* FROM errands e JOIN items i ON i.id=e.item_id AND i.user_id=e.user_id "
            "WHERE e.user_id=? AND i.state='waiting' "
            "AND e.waiting_since IS NOT NULL AND e.waiting_since<=? AND e.nudged_at IS NULL "
            "ORDER BY e.waiting_since"
        )
        async with self._db.execute(sql, (self._db.uid, before.astimezone(UTC).isoformat())) as cur:
            return [self._e(r) for r in await cur.fetchall()]

    async def nudges_on(self, day: str) -> int:
        async with self._db.execute(
            "SELECT n FROM nudges WHERE user_id=? AND day=?", (self._db.uid, day)
        ) as cur:
            row = await cur.fetchone()
        return 0 if row is None else int(row["n"])

    async def count_nudge(self, day: str) -> None:
        await self._db.execute(
            "INSERT INTO nudges (user_id, day, n) VALUES (?,?,1) "
            "ON CONFLICT(user_id, day) DO UPDATE SET n=n+1",
            (self._db.uid, day),
        )
        await self._db.commit()


def _cut(s: str, n: int) -> str:
    return display.fit(s, n)


class Errands:
    @property
    def _t(self) -> dict[str, Any]:  # F21-1: the language can change while running
        return _T[self._s.ui_lang]

    def __init__(
        self,
        hub: Hub,
        agent: ErrandsAgent,
        client: TgClient,
        settings: Settings,
        lock: Callable[[str], asyncio.Lock],
        promises: Promises | None = None,
        meetings: Meetings | None = None,
    ) -> None:
        self.hub, self._agent, self._client, self._s = hub, agent, client, settings
        self.promises = promises  # F9: due promises are items of this agent too
        self.meetings = meetings  # F10: the card before a meeting is an item of this agent too
        self._lock = lock
        self.store = ErrandStore(hub.db)
        hub.executed = self.executed
        hub.tick = self.tick
        hub.ended = self.ended
        hub.item_act = self.remind
        hub.read_state = self.read_state

    @staticmethod
    def hint(lang: str) -> str:
        return _T[lang]["nudge_hint"]

    def _clock(self, dt: datetime) -> str:
        return f"{dt.astimezone(ZoneInfo(self._s.timezone)):%H:%M}"

    # ── entry points ─────────────────────────────────────────────────────
    async def start(self, route: VoiceRoute) -> None:
        """ "Agree with X on ...": find the one chat, make the item, draft the first message."""
        if self.hub.agent == "paused":  # the AI does nothing while paused (INV-7)
            log.info("errand skipped: paused")
            return
        name = _cut(route.counterpart, WITH_MAX)
        now = self.hub.now()
        item = Item.model_validate(
            {
                "id": str(ULID()),
                "agent_id": "errands",
                "with": name,
                "state": "working",
                "title": _cut(self._t["title"].format(n=name), TITLE_MAX),
                "line": self._t["working"],
                "now": "",
                "updated_at": now,
                "was": _cut(self._t["was"].format(g=route.goal), ITEM_TEXT_MAX),
            }
        )
        found = await self._find(route.counterpart)
        if len(found) != 1:
            key = "none" if not found else "many"
            await self.hub.item_put(
                item.model_copy(
                    update={
                        "state": "failed",
                        "line": _cut(self._t[key].format(n=name), LINE_MAX),
                        "now": self._t[key].format(n=name),
                    }
                )
            )
            return
        chat_id, title = found[0]
        e = Errand(item.id, chat_id, title, route.goal)
        await self.hub.item_put(item)
        await self.store.add(e)
        async with self._lock(chat_id):
            await self._propose(e, ErrandInput(chat_id, title, route.goal, "start"), "command")

    async def take(
        self,
        chat_id: str,
        title: str,
        goal: str,
        items: list[SeriesItem],
        reply_to: int | None = None,
    ) -> bool:
        """F23: Inbox hands over a task of several steps (under the chat lock, like ``on_reply``).
        The item is born here with the chain; the agent reads the person's message itself, so
        the user is not asked again. False: nothing taken (paused)."""
        if self.hub.agent == "paused":  # INV-7
            return False
        await self.hub.withdraw_answered(chat_id)  # Inbox's own pending answer is now stale
        name = _cut(title, WITH_MAX)
        seed = Item.model_validate(
            {
                "id": str(ULID()), "agent_id": "inbox", "with": name, "state": "working",
                "title": _cut(self._t["title"].format(n=name), TITLE_MAX),
                "line": self._t["working"], "now": "", "was": self._t["was_handed"],
                "updated_at": self.hub.now(),
            }
        )  # fmt: skip
        item = await self.hub.handoffs.handoff(seed, "errands", "multistep", self._t["was_handed"])
        await self.hub.item_put(item)
        e = Errand(item.id, chat_id, title, goal)
        await self.store.add(e)
        await self._propose(
            e, ErrandInput(chat_id, title, goal, "reply", items, reply_to=reply_to), "incoming"
        )
        return True

    async def _pass_on(self, item: Item, to: str, reason: str) -> Item:
        """A step of the chain that owns no item (calendar, promises); blocked = not recorded."""
        if item.chain_id is None:
            return item
        try:
            return await self.hub.handoffs.handoff(item, to, reason)
        except HandoffBlocked as b:
            log.info("handoff to %s skipped: %s", to, b.code)
            return item

    async def _find(self, name: str) -> list[tuple[str, str]]:
        """Dialogs by name that the chat policy lets the AI use (INV-6); an exact title wins."""
        ok: list[tuple[str, str]] = []
        for chat_id, title in await self._client.find_chats(name):
            try:
                info = await self._client.chat_info(chat_id)
                if await self.hub.rules.permits(
                    info, lambda c=chat_id: self._client.is_archived(c)
                ):  # F27 rules
                    ok.append((chat_id, title))
            except Exception as e:  # one broken dialog must not hide the others
                log.warning("errand chat lookup failed: %s", type(e).__name__)
        exact = [c for c in ok if c[1].strip().lower() == name.strip().lower()]
        return exact if len(exact) == 1 else ok

    async def open_for(self, chat_id: str) -> Errand | None:
        return await self.store.open_for_chat(chat_id)

    async def on_reply(
        self, e: Errand, items: list[SeriesItem], reply_to: int | None = None
    ) -> None:
        """The person answered (called under the chat lock)."""
        if self.hub.agent == "paused":
            return
        await self.hub.withdraw_answered(e.chat_id)  # a pending Inbox card of this chat is stale
        await self._propose(
            e,
            ErrandInput(e.chat_id, e.chat_title, e.goal, "reply", items, reply_to=reply_to),
            "incoming",
        )

    async def reword(self, item_id: str, instruction: str) -> None:
        """ "Offer Sunday": the user's spoken instruction inside the errand (F7-4)."""
        e = await self.store.get(item_id)
        if e is None or self.hub.agent == "paused":
            return
        async with self._lock(e.chat_id):
            if self.hub.agent == "paused":  # paused while waiting for the lock (INV-7)  # pyright: ignore[reportUnnecessaryComparison]
                return
            inp = ErrandInput(
                e.chat_id, e.chat_title, e.goal, "instruction", instruction=instruction
            )
            await self._propose(e, inp, "command", working=True)

    # ── the work ─────────────────────────────────────────────────────────
    async def _propose(
        self, e: Errand, inp: ErrandInput, source: Any, working: bool = False
    ) -> bool:
        """Run the agent, put the outcome into the item and, if it proposes, into a card (a
        pending card of the item is rewritten, not duplicated). True: a card was made/updated."""
        item = await self.hub.items.get(e.item_id)
        if item is None or self.hub.agent == "paused":  # INV-7
            return False
        orig = item
        inp = replace(inp, known_now=item.now, known_ask=item.ask or "")
        if working:
            item = item.model_copy(
                update={
                    "state": "working",
                    "line": self._t["working"],
                    "updated_at": self.hub.now(),
                }
            )
            await self.hub.item_put(item)
        editing: Card | None = None
        if item.card_id and (editing := await self.hub.queue.begin_edit(item.card_id)):
            await self.hub.card_update(editing)
        cid = editing.id if editing else str(ULID())
        try:
            if self.hub.agent == "paused":  # paused mid-flight, right before the LLM call (INV-7)  # pyright: ignore[reportUnnecessaryComparison]
                raise _Paused
            hook = step_hook(self.hub.agent_step, cid, self._s.ui_lang)
            lang = await self.hub.langs.ctx(
                inp.chat_id, [i.text for i in inp.items if i.text], self.hub.now()
            )  # F33: no new text in the event = the cached language of the chat
            out = await self._agent.run(inp, hook, lang)
            made = await self._apply(e, item, inp, out, source, editing, cid, lang)
        except BaseException as exc:  # the card must never stay thinking
            if editing and (back := await self.hub.queue.cancel_edit(editing.id, self.hub.now())):
                await self.hub.card_update(back)
            if isinstance(exc, _Paused):
                if working:
                    await self.hub.item_put(orig)
                return False
            if not isinstance(exc, AgentError):
                raise
            code = exc.code
            log.error("errand %s: agent failed: %s", e.item_id, code)
            msg = self._t["failed"].format(c=code)
            await self.hub.item_put(
                item.model_copy(
                    update={
                        "state": "failed",
                        "line": _cut(msg, LINE_MAX),
                        "now": msg,
                        "updated_at": self.hub.now(),
                    }
                )
            )
            return False
        return made

    def _fields(self, item: Item, patch: dict[str, str]) -> dict[str, Any]:
        f: dict[str, Any] = {
            "title": _cut(patch.get("title", item.title), TITLE_MAX),
            "line": _cut(patch.get("line", item.line), LINE_MAX),
            "was": patch.get("was", item.was),
            "now": patch.get("now", item.now),
        }
        return f

    async def _apply(
        self,
        e: Errand,
        item: Item,
        inp: ErrandInput,
        out: ErrandOutcome,
        source: Any,
        editing: Card | None,
        cid: str,
        lang: LangCtx,
    ) -> bool:
        now = self.hub.now()
        f = self._fields(item, out.patch)
        draft = out.draft
        if draft is None or not draft.actions:
            state: ItemState = out.patch.get("state", "") or item.state  # type: ignore[assignment]
            if state == "working":
                state = "waiting"
            if editing:  # nothing to propose after all: the old proposal goes back untouched
                f["card_id"] = item.card_id
                if back := await self.hub.queue.cancel_edit(editing.id, now):
                    await self.hub.card_update(back)
            else:
                f["card_id"] = None
            ask = out.patch.get("ask") or (self._t["remind"] if state == "waiting" else None)
            act = out.patch.get("act") if out.patch.get("ask") else None
            await self.hub.item_put(
                item.model_copy(
                    update={**f, "state": state, "ask": ask, "act": act, "updated_at": now}
                )
            )
            if state == "waiting" and item.state != "waiting":
                await self.store.start_waiting(e.item_id, now)
            return False
        fields = {
            "gist": display.gist(draft.gist),
            "proposal": display.proposal(draft.proposal),
            "preview": draft.preview,
        }
        actions: list[Action] = list(draft.actions)
        if any(isinstance(a, CalCreateEvent) for a in actions):  # F23: the calendar took part
            item = await self._pass_on(item, CALENDAR, "calendar")
        self.hub.card_lang(cid, lang.thread_lang, draft.translation, draft.reply_translation)
        if editing:
            card = await self.hub.queue.set_pending(editing.id, now, actions=actions, **fields)
            if card is not None:
                await self.hub.card_update(card)
        else:
            card = await self.hub.queue.create(
                Card.model_validate(
                    {
                        "id": cid,
                        "version": 1,
                        "status": "pending",
                        "created_at": now,
                        "source": source,
                        "from": display.from_(e.chat_title),
                        **fields,
                        "actions": [a.model_dump() for a in actions],
                        "agent_id": "errands",
                    }
                ),
                now,
            )
            await self.hub.card_new(card)
        if card is None:
            return False
        silence = inp.event == "silence"
        ask = out.patch.get("ask") or (self._t["remind"] if silence else None)
        act = out.patch.get("act") if out.patch.get("ask") else None
        await self.hub.item_put(
            item.model_copy(
                update={
                    **f,
                    "state": "needs_you",  # a nudge card needs the user too: tile and bot count it
                    "ask": ask,
                    "act": act,
                    "card_id": card.id,
                    "updated_at": now,
                }
            )
        )
        return True

    async def read_state(self, chat_id: str, msg_id: int) -> bool | None:
        """True/False from Telegram's read marker; None when it cannot be asked."""
        try:
            return msg_id <= await self._client.read_outbox_max_id(chat_id)
        except Exception as e:
            log.warning("read state unavailable: %s", type(e).__name__)
            return None

    # ── after the executor ───────────────────────────────────────────────
    async def executed(self, card_id: str, res: ExecResult) -> None:
        item = await self.hub.items.by_card(card_id)
        if item is None or item.agent_id != "errands":
            return
        if self.meetings and self.meetings.owns(item):
            await self.meetings.executed(item, res)
            return
        if self.promises and (p := await self.promises.store.by_item(item.id)):
            await self.promises.executed(p, item, res)
            return
        e = await self.store.get(item.id)
        now = self.hub.now()
        if not res.ok:  # keep card_id only if retryable; else the item offers a fresh reminder
            msg = res.error
            await self.hub.item_put(
                item.model_copy(
                    update={
                        "state": "failed",
                        "line": _cut(msg, LINE_MAX),
                        "now": msg,
                        "ask": None if res.retry else self._t["remind"],
                        "act": None,
                        "card_id": item.card_id if res.retry else None,
                        "updated_at": now,
                    }
                )
            )
            return
        card = await self.hub.queue.get(card_id)
        deal = card is not None and any(isinstance(a, CalCreateEvent) for a in card.actions)
        t = self._clock(now)
        who = item.with_ or ""
        if deal:  # message and calendar event went out together: the errand is done
            upd: dict[str, Any] = {"state": "done", "line": self._t["done_line"]}
            item = await self._promise_of_deal(item, card, res)
        else:
            read = None  # only what is known goes into the phrase (F4-5)
            rec = await self.hub.receipts.get(res.receipt_id) if res.receipt_id else None
            if e is not None and rec is not None and rec.ref.isdigit():
                read = await self.read_state(e.chat_id, int(rec.ref))
            k = {None: "", False: "unread", True: "read"}[read]
            line = self._t["sent_line"].format(t=t) + (self._t[f"{k}_line"] if k else "")
            now_ = self._t["sent_now"].format(n=who, t=t) + (self._t[f"{k}_now"] if k else "")
            upd = {"state": "waiting", "line": _cut(line, LINE_MAX), "now": now_}
        await self.hub.item_put(
            item.model_copy(
                update={
                    **upd,
                    "ask": None if deal else self._t["remind"],  # S7 waiting: an action to tap
                    "act": None,
                    "card_id": None,
                    "receipt_id": res.receipt_id,
                    "updated_at": now,
                }
            )
        )
        if e is not None and not deal:
            await self.store.start_waiting(e.item_id, now)

    async def _promise_of_deal(self, item: Item, card: Card | None, res: ExecResult) -> Item:
        """F23: the agreed event is a promise of the user: noted with the event's time, then the
        chain ends at Promises. Only for an item that came down a chain; ids and the agent's
        own phrase only (INV-5)."""
        acts = card.actions if card else []
        ev = next((a for a in acts if isinstance(a, CalCreateEvent)), None)
        if self.promises is None or item.chain_id is None or ev is None:
            return item
        e = await self.store.get(item.id)
        rec = await self.hub.receipts.get(res.receipt_id) if res.receipt_id else None
        if e is None:
            return item
        msg_id = int(rec.ref) if rec is not None and rec.ref.isdigit() else 0
        what = display.fit(item.title, WHAT_MAX)
        made = await self.promises.store.add(
            Promise(str(ULID()), "mine", e.chat_id, e.chat_title, what, [], ev.start, "open",
                    msg_id, born_at=self.hub.now())
        )  # fmt: skip
        if not made:  # the same message already made a promise: nothing new to hand over
            return item
        return await self._pass_on(item, PROMISES, "promise")

    async def ended(self, card: Card) -> None:
        """Skipped, expired or cleared card: nothing was sent, the item waits without a dead id."""
        item = await self.hub.items.by_card(card.id)
        if item is None or item.agent_id != "errands":
            return
        if self.meetings and self.meetings.owns(item):
            await self.meetings.ended(item)
            return
        if self.promises and await self.promises.store.by_item(item.id):
            await self.promises.ended(item)
            return
        await self.hub.item_put(
            item.model_copy(
                update={
                    "state": "waiting",
                    "ask": self._t["remind"],
                    "act": None,
                    "card_id": None,
                    "updated_at": self.hub.now(),
                }
            )
        )
        if card.source == "proactive":  # a skipped nudge: the next one may come after new silence
            await self.store.start_waiting(item.id, self.hub.now())

    async def remind(self, item_id: str) -> bool:
        """Tap on an item without a card: the same follow-up as a nudge, not counted in F17-1.
        False: nothing to start (no errand, a card already, finished, paused). A promise item
        (F9) is snoozed instead."""
        if self.promises and (snoozed := await self.promises.snooze(item_id)) is not None:
            return snoozed
        e = await self.store.get(item_id)
        if e is None:
            return False
        async with self._lock(e.chat_id):  # checked inside: a second tap waits and finds a card
            item = await self.hub.items.get(item_id)
            if (
                item is None
                or item.card_id
                or item.state not in ("waiting", "failed")
                or self.hub.agent == "paused"
            ):
                return False
            await self.store.mark_nudged(item_id, self.hub.now())  # the tap is the reminder
            await self._propose(
                e, ErrandInput(e.chat_id, e.chat_title, e.goal, "silence"), "proactive"
            )
        return True

    # ── nudges ───────────────────────────────────────────────────────────
    async def tick(self) -> None:
        """F7-5 / F17-1: after ``errand_nudge_hours`` of silence one follow-up card per errand,
        at most ``nudges_per_day`` cards a local day. Idle while paused."""
        if self.hub.agent == "paused":
            return
        now = self.hub.now()
        day = now.astimezone(ZoneInfo(self._s.timezone)).date().isoformat()
        await self._nudge_silent(now, day)

        async def take() -> bool:  # F9 / F10: due promises and meeting cards share the day's cap
            if self._s.nudges_per_day - await self.store.nudges_on(day) <= 0:
                return False
            await self.store.count_nudge(day)
            return True

        if self.promises is not None:
            await self.promises.tick(take)
        if self.meetings is not None:
            await self.meetings.tick(take)

    async def _nudge_silent(self, now: datetime, day: str) -> None:
        room = self._s.nudges_per_day - await self.store.nudges_on(day)
        if room <= 0:
            return
        before = now - timedelta(hours=self._s.errand_nudge_hours)
        for e in await self.store.silent_since(before):
            if room <= 0:
                break
            async with self._lock(e.chat_id):
                # re-checked under the lock: a tap or another tick may have got here first
                room = self._s.nudges_per_day - await self.store.nudges_on(day)
                fresh = {x.item_id for x in await self.store.silent_since(before)}
                if room <= 0 or e.item_id not in fresh:
                    continue
                # marked first: a failing run must not fire again on every tick
                await self.store.mark_nudged(e.item_id, now)
                made = await self._propose(
                    e, ErrandInput(e.chat_id, e.chat_title, e.goal, "silence"), "proactive"
                )
                if made:
                    await self.store.count_nudge(day)
