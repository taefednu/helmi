"""CP3 F10: a card before a meeting with the open promises both ways (tz-v2 F10-1, F10-2).

Fake calendar, fake clock, fake bot outbox; no network, no sleeping."""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from nod.adapters.ports import CalEvent
from nod.meetings import Meetings, _knows  # pyright: ignore[reportPrivateUsage]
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


def meet(
    e: Env, minutes: float, who: str = "amal@example.com", eid: str = "ev1", title: str = "Sync"
) -> None:
    start = e.t + timedelta(minutes=minutes)
    e.cal.events.append(CalEvent(eid, title, start, start + timedelta(minutes=30), [who]))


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
# tz: F17-1
async def test_meeting_card_counts_toward_the_daily_nudge_cap(make: Callable[..., Any]) -> None:
    e: Env = await make()
    await e.add("intro to the investor", direction="theirs", due_at=DUE + timedelta(days=5))
    meet(e, 10)
    for _ in range(3):  # three nudges already today (local day of T0)
        await e.errands.store.count_nudge("2026-11-26")
    await e.errands.tick()
    assert await cards(e) == []
    e.t += timedelta(days=1)  # next local day, but the meeting is gone: move it too
    meet(e, 10, eid="ev2")
    await e.errands.tick()
    assert len(await cards(e)) == 1
    assert await e.errands.store.nudges_on("2026-11-27") == 1  # the card is counted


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


async def items(e: Env) -> list[Any]:
    return [i for i in await e.hub.items.by_agent("errands") if i.id.startswith("meet:")]


# tz: F10-1
async def test_only_mine_is_a_note_that_closes_when_the_meeting_starts(
    make: Callable[..., Any],
) -> None:
    e: Env = await make()
    await e.add("send the deck", direction="mine", due_at=DUE + timedelta(days=1))
    meet(e, 5)
    await e.errands.tick()
    [it] = await items(e)
    assert await cards(e) == [] and it.ask is None and it.card_id is None
    assert it.state == "waiting"  # nothing to tap: not needs_you
    e.t += timedelta(minutes=6)  # started; Google still returns it, as it is under way
    await e.errands.tick()
    [it] = await items(e)
    assert it.state == "done" and await cards(e) == []


# tz: F10-1
async def test_skipped_or_failed_meeting_card_is_done_after_the_start(
    make: Callable[..., Any],
) -> None:
    e: Env = await make()
    await e.add("intro", direction="theirs", due_at=DUE + timedelta(days=1))
    meet(e, 5)
    await e.errands.tick()
    [card] = await cards(e)
    await e.hub.decide(card.id, "skip", 1)
    [it] = await items(e)
    assert it.state == "waiting" and it.card_id is None
    await e.errands.tick()  # still before the start: the note stays
    assert (await items(e))[0].state == "waiting"
    e.t += timedelta(minutes=6)
    await e.errands.tick()
    assert (await items(e))[0].state == "done"
    failed = (await items(e))[0].model_copy(update={"state": "failed", "card_id": None})
    await e.hub.item_put(failed)
    e.cal.events.clear()  # the meeting is over and gone from the calendar
    await e.errands.tick()
    assert (await items(e))[0].state == "done"


# tz: F10-1
async def test_a_meeting_already_under_way_gets_no_card(make: Callable[..., Any]) -> None:
    e: Env = await make()
    await e.add("intro", direction="theirs", due_at=DUE + timedelta(days=1))
    meet(e, -20)  # started 20 minutes ago, ends in 10: Google returns it for timeMin = now
    assert await e.cal.upcoming(e.t, e.t + timedelta(minutes=11)) != []
    await e.errands.tick()
    assert await cards(e) == [] and await items(e) == []


@pytest.mark.parametrize(
    ("who", "attendee", "title", "hit"),
    [
        ("Ali", "Alina", "Sync", False),
        ("Ali", "ali@example.com", "Sync", True),
        ("Ali", "Ali Karimov", "Sync", True),
        ("Dan", "x@example.com", "Dance class", False),
        ("Dan", "x@example.com", "Lunch with Dan", True),
        ("Amal Karim", "x@example.com", "Call Amal", False),  # the title wants the full name
        ("Amal Karim", "amal@example.com", "Sync", True),
        ("Амал Каримов", "Амал", "Sync", True),
    ],
)
def test_knows_matches_whole_words(who: str, attendee: str, title: str, hit: bool) -> None:
    t0 = datetime(2026, 11, 26, tzinfo=UTC)
    assert _knows(CalEvent("e", title, t0, t0, [attendee]), who) is hit
