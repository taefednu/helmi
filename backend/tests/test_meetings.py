"""CP3 F10: a card before a meeting with the open promises both ways (tz-v2 F10-1, F10-2).

Fake calendar, fake clock, fake bot outbox; no network, no sleeping."""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any

import pytest

from nod.adapters.ports import CalEvent
from nod.meetings import Meetings
from nod.notify import Notifier
from tests.test_notify import Outbox
from tests.test_promises_due import DUE, Env


@pytest.fixture
async def make() -> AsyncIterator[Callable[..., Any]]:
    envs: list[Env] = []

    async def f(**kw: Any) -> Env:
        e = await Env(NOD_MEETING_POLL_SECONDS=0, **kw).open()
        e.errands.meetings = Meetings(e.hub, e.settings)  # the way live.py wires it
        envs.append(e)
        return e

    yield f
    for e in envs:
        await e.hub.close()
        await e.db.close()


def meet(e: Env, minutes: float, who: str = "amal@example.com", eid: str = "ev1") -> None:
    e.cal.events.append(CalEvent(eid, "Sync", e.t + timedelta(minutes=minutes), [who]))


async def settle(e: Env) -> None:
    await asyncio.sleep(0)
    await asyncio.gather(*list(e.hub._tasks))  # pyright: ignore[reportPrivateUsage]


async def cards(e: Env) -> list[Any]:
    return [c for c in await e.hub.queue.active() if c.status == "pending"]


# tz: F10-1
async def test_event_in_10_minutes_gives_one_card_with_both_directions(
    make: Callable[..., Any],
) -> None:
    e: Env = await make()
    await e.add("send the deck", direction="mine", due_at=DUE + timedelta(days=1))
    await e.add("intro to the investor", direction="theirs", due_at=DUE + timedelta(days=1))
    meet(e, 10)
    await e.errands.tick()
    [card] = await cards(e)
    assert "send the deck" in card.gist and "investor" in card.gist
    assert card.actions[0].kind == "tg.send_message" and card.actions[0].chat_id == "7"
    assert e.sent() == []  # a proposal only (INV-1)
    await e.errands.tick()
    assert len(await cards(e)) == 1  # not twice


# tz: F10-1
async def test_event_earlier_than_10_minutes_waits(make: Callable[..., Any]) -> None:
    e: Env = await make()
    await e.add("intro", direction="theirs", due_at=DUE + timedelta(days=1))
    meet(e, 10.5)  # inside the port window, outside the lead
    await e.errands.tick()
    assert await cards(e) == []
    e.t += timedelta(minutes=2)  # now 8.5 minutes ahead
    await e.errands.tick()
    assert len(await cards(e)) == 1


# tz: F10-1
async def test_no_promises_or_stranger_gives_no_card(make: Callable[..., Any]) -> None:
    e: Env = await make()
    meet(e, 5)
    await e.errands.tick()
    assert await cards(e) == []
    await e.add("intro", direction="theirs", counterpart="Bek", due_at=DUE + timedelta(days=1))
    await e.add("done one", direction="mine", state="done")
    await e.errands.tick()  # Amal is at the meeting, but his only promise is finished
    assert await cards(e) == []


# tz: F10-2
async def test_helmi_closed_sends_one_bot_notification(make: Callable[..., Any]) -> None:
    for opened, expect in ((False, 1), (True, 0)):
        e: Env = await make()
        box = Outbox()
        n = Notifier(box, e.settings, lambda e=e: e.t, lambda opened=opened: opened)
        e.hub.notify, e.hub.notify_item = n.card_new, n.item_needs_you
        await e.add("intro", direction="theirs", due_at=DUE + timedelta(days=1))
        await e.add("deck", direction="mine", due_at=DUE + timedelta(days=1))
        meet(e, 10)
        await e.errands.tick()
        await settle(e)
        assert len(box.sent) == expect and box.edits == []
