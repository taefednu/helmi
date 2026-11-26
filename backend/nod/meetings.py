"""Before a meeting (tz-v2 F10): shortly before a calendar event with a known correspondent,
one errand item (and a card) with the open promises in both directions.

Promises are the user's own and agent phrases (INV-5). The card only proposes a nudge to the
correspondent; nothing is sent here (INV-1). The bot notification is the usual one: the item goes
``needs_you`` and the hub's notifier stays quiet while Helmi is open on the glasses (F10-2)."""

import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from itertools import groupby
from math import ceil

from ulid import ULID

from nod import display
from nod.adapters.ports import CalEvent
from nod.executor import ExecResult
from nod.gateway import Hub
from nod.phrases import t
from nod.promises import Promise, PromiseStore
from nod.schemas import ITEM_LINE_MAX, ITEM_TITLE_MAX, ITEM_WITH_MAX, Card, Item, TgSendMessage
from nod.settings import Settings

log = logging.getLogger(__name__)

PREFIX = "meet:"  # item id: meet:<event id>:<chat id>, so a restart never makes a second card


def _word(w: str, hay: str) -> bool:
    return re.search(rf"\b{re.escape(w)}\b", hay) is not None


def _knows(ev: CalEvent, who: str) -> bool:
    """Is this correspondent at the meeting?

    ponytail: no stable link between a calendar attendee and a Telegram chat exists (attendees are
    names or emails), so the promise counterpart's name, or its first word of 3+ letters, is looked
    for as a whole word among the attendees ("Ali" is not "Alina"), and only the full name in the
    title ("Dan" is not "Dance class"). A namesake can match; add a name <-> email map in the
    people notes if it bites."""
    name, who_words = who.casefold().strip(), who.split()
    first = who_words[0].casefold() if who_words else ""
    people = " ".join(ev.attendees).casefold()
    return bool(name) and (
        _word(name, ev.title.casefold())
        or _word(name, people)
        or (len(first) >= 3 and _word(first, people))
    )


class Meetings:
    def __init__(self, hub: Hub, settings: Settings) -> None:
        self.hub, self._s = hub, settings
        self.store = PromiseStore(hub.db)
        self._next: datetime | None = None  # the calendar is not asked before this

    @staticmethod
    def owns(item: Item) -> bool:
        return item.id.startswith(PREFIX)

    async def tick(self, take: Callable[[], Awaitable[bool]]) -> None:
        """Calendar failure or a broken event never raises: no card is better than a loud tick."""
        if self.hub.agent == "paused":  # INV-7
            return
        now = self.hub.now()
        if self._next is not None and now < self._next:
            return
        self._next = now + timedelta(seconds=self._s.meeting_poll_seconds)
        try:
            lead = now + timedelta(minutes=self._s.meeting_lead_minutes)
            # the port's end is exclusive and a card is due at exactly lead: ask a minute more
            events = await self.hub.ports.calendar.upcoming(now, lead + timedelta(minutes=1))
            await self._close_notes(events, now)
            # Google also returns an event already under way: a card is for the coming ones only
            events = [ev for ev in events if now <= ev.start <= lead]
            open_ = [p for p in await self.store.all() if p.state in ("open", "overdue")]
            for ev in events:
                hers = sorted((p for p in open_ if _knows(ev, p.counterpart)), key=_chat)
                for chat_id, group in groupby(hers, key=_chat):
                    await self._card(ev, chat_id, list(group), now, take)
        except Exception as e:
            log.warning("meetings tick failed: %s", type(e).__name__)

    async def _close_notes(self, events: list[CalEvent], now: datetime) -> None:
        """A meeting item with nothing to tap (a note, a skipped or failed card) is done once the
        meeting has started (or is gone from the calendar): never an item that does nothing."""
        coming = {ev.id for ev in events if ev.start > now}
        for it in await self.hub.items.by_agent("errands"):
            if not self.owns(it) or it.card_id or it.state not in ("waiting", "failed"):
                continue
            if it.id.removeprefix(PREFIX).rsplit(":", 1)[0] in coming:
                continue
            done = {"state": "done", "line": t(self._s.ui_lang, "meet_done"), "ask": None}
            await self.hub.item_put(it.model_copy(update={**done, "updated_at": now}))

    async def _card(
        self,
        ev: CalEvent,
        chat_id: str,
        ps: list[Promise],
        now: datetime,
        take: Callable[[], Awaitable[bool]],
    ) -> None:
        lang, item_id = self._s.ui_lang, f"{PREFIX}{ev.id}:{chat_id}"
        if await self.hub.items.get(item_id) is not None:
            return
        who = ps[0].counterpart
        lines = [
            t(
                lang,
                "meet_mine" if p.direction == "mine" else "meet_theirs",
                n=p.counterpart,
                w=p.what,
            )
            for p in sorted(ps, key=lambda p: p.direction != "mine")  # mine first, as on S13
        ]
        body = " ".join(lines)
        theirs = next((p for p in ps if p.direction == "theirs"), None)
        card: Card | None = None
        if theirs is not None:
            if not await take():  # F17-1: over the day's cap, so no card (retried while it is near)
                return
            preview = t(lang, "meet_nudge", w=theirs.what)
            card = await self.hub.queue.create(
                Card.model_validate(
                    {
                        "id": str(ULID()),
                        "version": 1,
                        "status": "pending",
                        "created_at": now,
                        "source": "proactive",
                        "from": display.from_(who),
                        "gist": display.gist(body),
                        "proposal": display.proposal(t(lang, "meet_ask", n=who).rstrip("?")),
                        "preview": preview,
                        "agent_id": "errands",
                        "actions": [
                            TgSendMessage(
                                kind="tg.send_message",
                                chat_id=chat_id,
                                chat_title=who,
                                text=preview,
                            ).model_dump()
                        ],
                    }
                ),
                now,
            )
        mins = max(1, ceil((ev.start - now).total_seconds() / 60))
        await self.hub.item_put(
            Item.model_validate(
                {
                    "id": item_id,
                    "agent_id": "errands",
                    "with": display.fit(who, ITEM_WITH_MAX),
                    "title": display.fit(t(lang, "meet_title", n=who), ITEM_TITLE_MAX),
                    "line": display.fit(t(lang, "meet_line", m=mins), ITEM_LINE_MAX),
                    "state": "needs_you" if card else "waiting",  # a note has nothing to tap
                    "was": body,
                    "now": body,
                    "ask": t(lang, "meet_ask", n=who) if card else None,
                    "card_id": card.id if card else None,
                    "updated_at": now,
                }
            )
        )
        if card is not None:
            await self.hub.card_new(card)

    async def executed(self, item: Item, res: ExecResult) -> None:
        upd: dict[str, object] = (
            {"state": "done", "line": t(self._s.ui_lang, "meet_done"), "receipt_id": res.receipt_id}
            if res.ok
            else {
                "state": "failed",
                "line": display.fit(res.error, ITEM_LINE_MAX),
                "now": res.error,
            }
        )
        await self.hub.item_put(
            item.model_copy(
                update={**upd, "ask": None, "card_id": None, "updated_at": self.hub.now()}
            )
        )

    async def ended(self, item: Item) -> None:
        """Card skipped or expired: nothing was sent; the item stays as a note."""
        await self.hub.item_put(
            item.model_copy(
                update={
                    "state": "waiting",
                    "ask": None,
                    "card_id": None,
                    "updated_at": self.hub.now(),
                }
            )
        )


def _chat(p: Promise) -> str:
    return p.chat_id
