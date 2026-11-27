"""Helmi bot notifications (tz-v2 F3): a card that needs the owner, while Helmi is closed.

The first card of a window goes out at once; cards that follow inside the window do not make
more messages, they edit that one to "... N more waiting". Quiet while Helmi is open on the
glasses. Texts are agent phrases (who + gist), built here and never logged.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Literal, Protocol

from nod.schemas import Card, Item
from nod.settings import Settings

TEXT_MAX = 80
# Cards that make the owner act. Typing, hidden, catch-up and the owner's own commands never do.
NOTIFY_SOURCES = ("incoming", "proactive")

_COPY = {
    "en": ("{who}: {gist} — reply ready", ". {n} more waiting"),
    "ru": ("{who}: {gist} — ответ готов", ". Ещё {n} ждут"),
}
_ITEM_HEAD = {"en": "{who}: {gist} — needs your ok", "ru": "{who}: {gist} — нужно твоё ок"}


class Outbox(Protocol):
    async def send(self, text: str) -> int | None: ...
    async def edit(self, message_id: int, text: str) -> bool: ...


def notice(
    lang: Literal["en", "ru"], who: str, gist: str, more: int = 0, item: bool = False
) -> str:
    """Who + gist + "reply ready" (+ "N more waiting"), cut to TEXT_MAX by shortening the gist."""
    head, tail = _COPY[lang]
    if item:
        head = _ITEM_HEAD[lang]
    suffix = tail.format(n=more) if more else ""
    room = TEXT_MAX - len(head.format(who=who, gist="")) - len(suffix)
    if len(gist) > room:
        gist = gist[: max(room - 1, 0)].rstrip() + "…"
    return head.format(who=who, gist=gist) + suffix


class Notifier:
    def __init__(
        self,
        bot: Outbox,
        settings: Settings,
        now: Callable[[], datetime],
        glasses_open: Callable[[], bool],
        card_sink: Callable[[Card], Awaitable[None]] | None = None,
        duplicate: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        self.bot, self.settings, self.now, self.glasses_open = bot, settings, now, glasses_open
        # F26: with a sink the card itself goes to the bot instead of "reply ready", when the
        # glasses are not open (or the user asked for a copy): one surface at a time (F26-4)
        self.card_sink, self.duplicate = card_sink, duplicate
        self._lock = asyncio.Lock()
        self._until: datetime | None = None  # end of the window of the last message
        self._msg: int | None = None
        self._first: tuple[str, str] = ("", "")
        self._more = 0
        self._item = False

    async def _to_bot(self) -> bool:
        if self.card_sink is None:
            return False
        return not self.glasses_open() or (self.duplicate is not None and await self.duplicate())

    async def card_new(self, card: Card) -> None:
        if card.status != "pending" or card.source not in NOTIFY_SOURCES:
            return
        if self.card_sink is not None and await self._to_bot():
            await self.card_sink(card)  # the card has its own message: no notice, no batching
            return
        # errand cards go through item_needs_you: one message per errand, not two
        if card.agent_id == "errands":
            return
        await self._push(card.from_, card.gist, False)

    async def item_needs_you(self, item: Item) -> None:
        if item.card_id and await self._to_bot():
            return  # its card is in the bot already
        await self._push(item.with_ or item.title, item.line, True)

    async def _push(self, who: str, gist: str, item: bool) -> None:
        if self.glasses_open():
            return
        lang = self.settings.ui_lang
        async with self._lock:
            now = self.now()
            if self._msg is not None and self._until is not None and now < self._until:
                self._more += 1
                await self.bot.edit(self._msg, notice(lang, *self._first, self._more, self._item))
                return
            msg = await self.bot.send(notice(lang, who, gist, item=item))
            if msg is None:
                return
            window = timedelta(seconds=self.settings.notify_batch_seconds)
            self._until, self._msg, self._more = now + window, msg, 0
            self._first, self._item = (who, gist), item
