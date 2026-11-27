# ruff: noqa: RUF001  # Cyrillic phrases for the ru interface
"""CP3 P4: due promises become errand items (tz-v2 F9-3, F9-4, F9-5; F17-1 cap shared; INV-1/7).

Fake Drive, fake Telegram, fake clock; the model is an empty script, so any agent call fails the
test (a promise never needs one). Nothing here sleeps or touches a network."""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from nod.adapters.fake import FakeCalendar, FakeDrive, FakeTelegram
from nod.adapters.telegram import LiveTelegramPort, TelegramLink
from nod.agent.claude import ClaudeRuntime
from nod.agent.errands import ErrandsAgent
from nod.chat_policy import ChatInfo
from nod.db import OWNER_ID, UserDb, open_db
from nod.errands import Errands
from nod.executor import Ports
from nod.gateway import Hub
from nod.memory import Memory
from nod.promises import Promise, PromiseFound, Promises
from nod.queue import Queue
from nod.schemas import Item, TgSendLink, TgSendMessage
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_agent_support import FakeClient, FakeReader

T0 = datetime(2026, 11, 26, 6, 30, tzinfo=UTC)  # Thu 11:30 Tashkent
DUE = T0 - timedelta(minutes=5)


class Env:
    def __init__(self, **kw: Any) -> None:
        self.settings = Settings(_env_file=None, NOD_MODE="mock", NOD_UNDO_SECONDS=0, **kw)  # type: ignore[call-arg]
        self.t = T0
        self.n = 0
        self.client = FakeClient()  # empty: an agent run would raise
        self.port, self.cal, self.drive = FakeTelegram(), FakeCalendar(), FakeDrive()
        self.locks: dict[str, asyncio.Lock] = {}

    async def detect(self, *a: Any) -> PromiseFound:
        raise AssertionError("no detection here")

    async def open(self) -> "Env":
        self.db = await open_db(":memory:")
        self.hub = Hub(
            UserDb(self.db, OWNER_ID),
            Queue(UserDb(self.db, OWNER_ID), 120),
            Ports(self.port, self.cal),
            self.settings,
            lambda: self.t,
        )
        self.hub.memory = Memory(UserDb(self.db, OWNER_ID), self.drive, self.settings)
        lock: Callable[[str], asyncio.Lock] = lambda c: self.locks.setdefault(c, asyncio.Lock())  # noqa: E731
        self.promises = Promises(self.hub, self.detect, self.settings, lock)
        agent = ErrandsAgent(
            ClaudeRuntime(self.client, "m"), FakeReader(), self.cal.busy, self.settings,
            lambda: self.t, "",
        )  # fmt: skip
        self.errands = Errands(self.hub, agent, FakeTg(), self.settings, lock, self.promises)
        return self

    async def add(self, what: str = "send the deck", **kw: Any) -> Promise:
        self.n += 1
        d: dict[str, Any] = {
            "id": f"p{self.n}", "direction": "mine",
            "chat_id": "7", "counterpart": "Amal", "what": what, "keywords": ["pitch"],
            "due_at": DUE, "state": "open", "source_msg_id": self.n,
        }  # fmt: skip
        p = Promise(**(d | kw))
        assert await self.promises.store.add(p)
        return p

    async def put_file(self, name: str) -> str:
        """An upload through Helmi (the «Files» folder); returns its Drive link."""
        assert self.hub.memory is not None
        return (await self.hub.memory.add_file(name, "application/pdf", b"x"))[1]

    async def item(self, p: Promise) -> Item:
        got = await self.promises.store.get(p.id)
        assert got is not None and got.item_id
        it = await self.hub.items.get(got.item_id)
        assert it is not None
        return it

    async def state(self, p: Promise) -> str:
        got = await self.promises.store.get(p.id)
        assert got is not None
        return got.state

    async def approve(self, card_id: str) -> None:
        card = await self.hub.queue.get(card_id)
        assert card is not None
        await self.hub.decide(card_id, "approve", card.version)
        await asyncio.sleep(0)
        await self.hub.run_due()
        await asyncio.gather(*list(self.hub._tasks))  # pyright: ignore[reportPrivateUsage]

    def sent(self) -> list[str]:
        return [c[0] for c in self.port.calls if c[0].startswith("send_")]


@pytest.fixture
async def make() -> AsyncIterator[Callable[..., Any]]:
    envs: list[Env] = []

    async def f(**kw: Any) -> Env:
        e = await Env(**kw).open()
        envs.append(e)
        return e

    yield f
    for e in envs:
        await e.hub.close()
        await e.db.close()


# tz: F9-3, F9-5
async def test_f9_3_due_mine_with_a_file_is_a_card_with_the_link(make: Callable[..., Any]) -> None:
    e: Env = await make(NOD_LANG="ru")
    link = await e.put_file("Helmi pitch v3.pdf")
    p = await e.add()
    await e.errands.tick()
    it = await e.item(p)
    assert it.state == "needs_you" and it.agent_id == "errands" and it.card_id
    assert (
        "Helmi pitch v3.pdf" in it.now
        and it.ask == "Отправить?"
        and it.title.startswith("Обещание")
    )
    card = await e.hub.queue.get(it.card_id)
    assert card is not None and card.status == "pending" and card.source == "proactive"
    (act,) = card.actions
    assert isinstance(act, TgSendLink) and act.chat_id == "7" and act.url == link
    assert e.sent() == [] and await e.state(p) == "overdue"  # F9-5 / INV-1: nothing went out
    assert e.client.messages.calls == []  # and no agent ran
    await e.approve(it.card_id)
    assert e.sent() == ["send_link"] and await e.state(p) == "done"
    assert (await e.item(p)).state == "done"


# tz: INV-8
async def test_inv8_preview_is_what_telegram_gets_byte_for_byte(make: Callable[..., Any]) -> None:
    e: Env = await make(NOD_LANG="ru")
    fake = FakeTg(authorized=True)  # the real port and client, a fake Telethon behind them
    fake.infos["7"] = ChatInfo("private", 7, 7)
    link = TelegramLink(fake)
    await link.start()
    e.hub.ports = Ports(LiveTelegramPort(link, e.settings, sleep=_nosleep), e.cal)
    await e.put_file("Helmi pitch v3.pdf")
    p = await e.add()
    await e.errands.tick()
    it = await e.item(p)
    assert it.card_id
    card = await e.hub.queue.get(it.card_id)
    assert card is not None and "\n" in card.preview
    await e.approve(it.card_id)
    assert [text for _, text, _ in fake.sent] == [card.preview]
    assert "\n" in fake.sent[0][1]


async def _nosleep(_: float) -> None:
    return None


# tz: F9-4
async def test_f9_4_no_file_is_an_honest_phrase_and_a_snooze(make: Callable[..., Any]) -> None:
    e: Env = await make(NOD_LANG="ru")
    p = await e.add()
    await e.errands.tick()
    it = await e.item(p)
    assert it.state == "needs_you" and it.card_id is None
    assert it.now == "Файл не нашёл." and it.ask == "Напомнить себе через час?"
    assert await e.hub.queue.active() == [] and e.sent() == []
    assert await e.errands.remind(it.id)  # the tap on the item: snooze, not a card
    assert (await e.item(p)).state == "waiting" and await e.state(p) == "open"
    e.t = T0 + timedelta(minutes=59)
    await e.errands.tick()
    assert await e.state(p) == "open"  # not yet
    e.t = T0 + timedelta(minutes=61)
    await e.put_file("pitch.pdf")  # it has appeared meanwhile
    await e.errands.tick()
    assert (await e.item(p)).card_id and e.sent() == []


async def test_f9_4_a_broken_drive_says_not_found(make: Callable[..., Any]) -> None:
    e: Env = await make()
    e.drive.fail_on = {"find"}
    p = await e.add()
    await e.errands.tick()
    it = await e.item(p)
    assert it.card_id is None and it.now == "Couldn't find the file."


async def test_no_keywords_or_no_memory_is_not_found(make: Callable[..., Any]) -> None:
    e: Env = await make()
    await e.put_file("pitch.pdf")
    p = await e.add(keywords=[])
    e.hub.memory = None
    q = await e.add(keywords=["pitch"], chat_id="8")
    await e.errands.tick()
    assert (await e.item(p)).card_id is None and (await e.item(q)).card_id is None


async def test_notes_of_helmi_are_never_offered(make: Callable[..., Any]) -> None:
    e: Env = await make()
    assert e.hub.memory is not None
    await e.hub.memory.person_doc("7", "pitch notes")  # a private note whose name matches
    p = await e.add()
    await e.errands.tick()
    assert (await e.item(p)).card_id is None


async def test_a_file_outside_the_files_folder_is_never_offered(make: Callable[..., Any]) -> None:
    e: Env = await make()
    assert e.hub.memory is not None
    await e.hub.memory.ensure()
    await e.drive.create_doc("pitch.pdf", "somewhere", "")  # dropped into Drive by hand
    root = await e.hub.memory.root_id()
    assert root
    await e.drive.create_doc("pitch.pdf", root, "")  # or in the memory root
    p = await e.add()
    await e.errands.tick()
    assert (await e.item(p)).card_id is None and e.sent() == []


# tz: F9-5
async def test_due_theirs_is_a_polite_reminder_card(make: Callable[..., Any]) -> None:
    e: Env = await make()
    p = await e.add("send the acts", direction="theirs", counterpart="Client X")
    await e.errands.tick()
    it = await e.item(p)
    assert it.state == "needs_you" and it.card_id and it.ask == "Remind them?"
    assert "answer" not in it.now and "no word" not in it.line  # nobody checked the chat
    card = await e.hub.queue.get(it.card_id)
    assert card is not None
    (act,) = card.actions
    assert isinstance(act, TgSendMessage) and "send the acts" in act.text and e.sent() == []
    await e.approve(it.card_id)
    assert e.sent() == ["send_message"] and await e.state(p) == "done"


async def test_skipped_card_leaves_the_item_with_a_snooze(make: Callable[..., Any]) -> None:
    e: Env = await make()
    p = await e.add("send the acts", direction="theirs")
    await e.errands.tick()
    it = await e.item(p)
    assert it.card_id
    await e.hub.decide(it.card_id, "skip", 1)
    it = await e.item(p)
    assert it.state == "waiting" and it.card_id is None and it.ask == "Remind me in an hour?"
    assert await e.errands.remind(it.id) and await e.state(p) == "open"
    assert e.sent() == []


async def test_f17_1_cap_is_shared_with_errand_nudges(make: Callable[..., Any]) -> None:
    e: Env = await make(NOD_NUDGES_PER_DAY=2)
    a, b, c = await e.add("a"), await e.add("b", chat_id="8"), await e.add("c", chat_id="9")
    await e.errands.tick()
    assert [await e.state(x) for x in (a, b, c)] == ["overdue", "overdue", "open"]
    day = "2026-11-26"
    assert await e.errands.store.nudges_on(day) == 2
    await e.errands.tick()  # same day: still capped
    assert await e.state(c) == "open"
    e.t += timedelta(days=1)  # the next local day
    await e.errands.tick()
    assert await e.state(c) == "overdue"


async def test_f17_1_nudges_already_sent_use_up_the_cap(make: Callable[..., Any]) -> None:
    e: Env = await make(NOD_NUDGES_PER_DAY=1)
    await e.errands.store.count_nudge("2026-11-26")
    p = await e.add()
    await e.errands.tick()
    assert await e.state(p) == "open"


# tz: INV-7
async def test_inv7_paused_surfaces_nothing(make: Callable[..., Any]) -> None:
    e: Env = await make()
    p = await e.add()
    e.hub.agent = "paused"
    await e.errands.tick()
    assert await e.state(p) == "open"
    assert await e.promises.snooze("nope") is None


async def test_not_yet_due_stays_open(make: Callable[..., Any]) -> None:
    e: Env = await make()
    p = await e.add(due_at=T0 + timedelta(minutes=1))
    await e.errands.tick()
    assert await e.state(p) == "open"


async def test_long_names_fit_the_item_budgets(make: Callable[..., Any]) -> None:
    e: Env = await make(NOD_LANG="ru")
    p = await e.add("я" * 46, counterpart="Ж" * 60, direction="theirs")
    await e.errands.tick()
    it = await e.item(p)
    assert it.state == "needs_you" and len(it.title) <= 46 and len(it.with_ or "") <= 20


async def test_the_same_promise_surfaces_once(make: Callable[..., Any]) -> None:
    e: Env = await make()
    p = await e.add("send the acts", direction="theirs")
    await e.errands.tick()
    await e.errands.tick()
    assert len(await e.hub.queue.active()) == 1 and await e.state(p) == "overdue"


async def test_a_failed_surface_puts_the_promise_back_with_a_snooze(
    make: Callable[..., Any],
) -> None:
    e: Env = await make()
    p = await e.add("send the acts", direction="theirs")
    real = e.hub.item_put

    async def boom(item: Item) -> None:
        raise RuntimeError("db is down")

    e.hub.item_put = boom  # type: ignore[method-assign]
    await e.errands.tick()
    got = await e.promises.store.get(p.id)
    assert got is not None and got.state == "open" and got.due_at == T0 + timedelta(minutes=60)
    e.hub.item_put = real  # type: ignore[method-assign]
    e.t += timedelta(minutes=61)
    await e.errands.tick()
    assert await e.state(p) == "overdue"  # it comes back and is surfaced
