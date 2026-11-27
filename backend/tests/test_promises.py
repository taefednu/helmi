"""CP3 P4: promises (tz-v2 F9-1, F9-2; INV-5/6/7). Scripted detector and fake Telegram: no network,
no sleeping. The real model is judged by tests/evals/test_promise_evals.py."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.adapters.tg_client import IncomingMessage
from nod.agent.runtime import AgentError
from nod.chat_policy import ChatInfo
from nod.db import OWNER_ID, UserDb, open_db
from nod.executor import Ports
from nod.gateway import Hub
from nod.live import LiveIngest
from nod.promises import Direction, Promise, PromiseFound, detect_promise, resolve_due
from nod.queue import Queue
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_agent_support import FakeClient, reply, text

CANARY = "CANARY-7f3a"  # the same marker as test_privacy.py
T0 = datetime(2026, 11, 26, 6, 30, tzinfo=UTC)  # Thu 11:30 Tashkent


def found(**kw: Any) -> PromiseFound:
    base: dict[str, Any] = {
        "is_promise": True, "confidence": 0.9, "what": "send the deck", "keywords": ["deck"],
        "day": "tomorrow", "weekday": 0, "date": "", "time": "",
    }  # fmt: skip
    return PromiseFound(**(base | kw))


def settings(**kw: Any) -> Settings:
    return Settings(_env_file=None, NOD_MODE="mock", **kw)  # type: ignore[call-arg]


# ── due dates ────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("now", "direction", "kw", "want"),
    [
        (T0, "mine", {}, "2026-11-27T10:00"),  # F9-1: tomorrow 10:00
        (T0, "theirs", {"day": "weekday", "weekday": 4}, "2026-11-27T18:00"),  # F9-2: Fri 18:00
        (T0, "theirs", {"day": "weekday", "weekday": 3}, "2026-12-03T18:00"),  # same day: next week
        (T0, "mine", {"time": "9:30"}, "2026-11-27T09:30"),  # a named time wins
        (T0, "mine", {"time": "25:99"}, "2026-11-27T10:00"),  # junk time: the default
        (T0, "mine", {"day": "today"}, "2026-11-26T18:00"),  # 10:00 is past: evening
        (T0, "mine", {"day": "date", "date": "2026-12-01"}, "2026-12-01T10:00"),
        # 22:30 Thu in Tashkent is 17:30 UTC: "tomorrow" is Friday; at 01:30 Fri local (20:30 UTC
        # Thu) it is Saturday, whatever the UTC date says
        (datetime(2026, 11, 26, 20, 30, tzinfo=UTC), "mine", {}, "2026-11-28T10:00"),
        (datetime(2026, 11, 26, 17, 30, tzinfo=UTC), "mine", {}, "2026-11-27T10:00"),
        (
            datetime(2026, 11, 26, 16, 0, tzinfo=UTC),
            "mine",
            {"day": "today"},
            "2026-11-26T22:00",
        ),  # 21:00 local, 18:00 past: +1 h
    ],
)
def test_resolve_due(now: datetime, direction: Direction, kw: dict[str, Any], want: str) -> None:
    due = resolve_due(found(**kw), direction, now, settings())
    assert due is not None and due.isoformat().startswith(want) and due.utcoffset() is not None
    assert due.isoformat().endswith("+05:00")


@pytest.mark.parametrize(
    "kw",
    [{"day": "none"}, {"day": "date", "date": "yesterday"}, {"day": "date", "date": "2026-11-01"},
     {"day": "weekday", "weekday": 9}],
)  # fmt: skip
def test_resolve_due_without_a_usable_day_is_none(kw: dict[str, Any]) -> None:
    assert resolve_due(found(**kw), "mine", T0, settings()) is None


# ── detector plumbing ────────────────────────────────────────────────────
def verdict(**kw: Any) -> Any:
    return reply(text(found(**kw).model_dump_json()), stop="end_turn")


async def test_detect_sends_the_message_as_data_and_parses_the_verdict() -> None:
    c = FakeClient(verdict())
    now = datetime(2026, 11, 26, 11, 30, tzinfo=UTC)
    f = await detect_promise(c, "haiku", "mine", "скину презу завтра", now, 5)  # type: ignore[arg-type]
    call = c.messages.calls[0]
    assert f.is_promise and call["model"] == "haiku"
    assert "скину презу завтра" in call["messages"][0]["content"]
    assert "2026-11-26 Thursday" in call["messages"][0]["content"]
    assert "скину презу" not in str(call["system"])
    assert call["output_config"]["format"]["type"] == "json_schema"


@pytest.mark.parametrize(
    ("msg", "code"),
    [
        (reply(text("not json"), stop="end_turn"), "bad_output"),
        (reply(text(""), stop="refusal"), "refusal"),
    ],
)
async def test_detect_failures_are_typed(msg: Any, code: str) -> None:
    with pytest.raises(AgentError) as e:
        await detect_promise(FakeClient(msg), "haiku", "mine", "x", T0, 5)  # type: ignore[arg-type]
    assert e.value.code == code


# ── the wiring: outgoing and incoming messages ───────────────────────────
class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class Env:
    def __init__(self, **kw: Any) -> None:
        self.settings = settings(**kw)
        self.verdicts: list[PromiseFound | Exception] = []
        self.calls: list[tuple[Direction, str]] = []
        self.tg = FakeTg(authorized=True)
        self.tg.infos = {
            "7": ChatInfo("private", 7, 7, ("amal",)),
            "9": ChatInfo("group", 9, -9),
            "5": ChatInfo("private", 5, 5, ("boss",)),
        }
        self.clock = Clock()

    async def detect(self, direction: Direction, body: str, now: datetime) -> PromiseFound:
        self.calls.append((direction, body))
        v = self.verdicts.pop(0) if self.verdicts else found(is_promise=False)
        if isinstance(v, Exception):
            raise v
        return v

    async def open(self) -> "Env":
        self.db = await open_db(":memory:")
        self.hub = Hub(
            UserDb(self.db, OWNER_ID),
            Queue(UserDb(self.db, OWNER_ID), 120),
            Ports(FakeTelegram(), FakeCalendar()),
            self.settings,
            lambda: T0,
        )
        self.ingest = LiveIngest(
            self.hub,
            None,
            _NoRuntime(),
            None,
            None,
            self.clock,
            False,
            promise_fn=self.detect,  # type: ignore[arg-type]
        )
        await self.ingest.attach(self.tg)
        return self

    async def settle(self) -> list[Promise]:
        while self.hub._tasks:  # pyright: ignore[reportPrivateUsage]
            await asyncio.gather(*list(self.hub._tasks))  # pyright: ignore[reportPrivateUsage]
        return await self.ingest._promises.store.all()  # type: ignore[union-attr]  # pyright: ignore

    async def out(self, **kw: Any) -> list[Promise]:
        for h in self.tg.out_handlers:
            await h(msg(**kw))
        return await self.settle()

    async def incoming(self, body: str, **kw: Any) -> list[Promise]:
        for h in self.tg.handlers:
            await h(msg(text=body, **kw))
        self.clock.t += 1000  # the series closes
        await self.ingest.close_due()
        return await self.settle()


class _NoRuntime:
    async def run(self, **kw: Any) -> None:
        raise AssertionError("the agent must not run in these tests")


async def _no() -> bool:
    return False


async def _audio() -> bytes:
    return b""


def msg(**kw: Any) -> IncomingMessage:
    base = IncomingMessage(
        chat=ChatInfo("private", 7, 7, ("amal",)), chat_title="Amal", sender_name="Amal",
        msg_id=42, text=CANARY, voice_seconds=None, service=False, is_archived=_no,
        download_voice=_audio,
    )  # fmt: skip
    return replace(base, **kw)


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


# tz: F9-1
async def test_f9_1_outgoing_promise_is_mine_due_tomorrow_ten(make: Callable[..., Any]) -> None:
    e: Env = await make()
    e.verdicts = [found()]
    (p,) = await e.out(text="скину презу завтра")
    assert (p.direction, p.counterpart, p.chat_id, p.what, p.state) == (
        "mine", "Amal", "7", "send the deck", "open",
    )  # fmt: skip
    assert p.due_at == datetime(2026, 11, 27, 5, 0, tzinfo=UTC) and p.keywords == ["deck"]
    assert e.calls == [("mine", "скину презу завтра")]


# tz: F9-2
async def test_f9_2_incoming_promise_is_theirs_due_friday_eighteen(
    make: Callable[..., Any],
) -> None:
    e: Env = await make()
    e.verdicts = [found(what="send the acts", day="weekday", weekday=4)]
    (p,) = await e.incoming("акты будут в пятницу")
    assert (p.direction, p.counterpart, p.what) == ("theirs", "Amal", "send the acts")
    assert p.due_at == datetime(2026, 11, 27, 13, 0, tzinfo=UTC)  # 18:00 Tashkent
    assert e.calls == [("theirs", "акты будут в пятницу")]


@pytest.mark.parametrize(
    "v",
    [
        found(is_promise=False),
        found(confidence=0.5),  # doubtful: nothing
        found(day="none"),
        found(what="  "),
        AgentError("timeout"),
    ],
)
async def test_doubtful_detections_create_nothing(make: Callable[..., Any], v: Any) -> None:
    e: Env = await make()
    e.verdicts = [v]
    assert await e.out() == []


async def test_same_message_makes_one_promise(make: Callable[..., Any]) -> None:
    e: Env = await make()
    e.verdicts = [found(), found()]
    await e.out()
    assert len(await e.out()) == 1


# tz: INV-5
async def test_inv5_no_message_text_in_the_table_or_the_logs(
    make: Callable[..., Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    e: Env = await make()
    e.verdicts = [found(), found(day="weekday", weekday=4)]
    await e.out()
    await e.incoming(CANARY, msg_id=43)
    async with e.db.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
        tables = [r["name"] for r in await cur.fetchall()]
    dump = ""
    for t in tables:  # every table, not only promises: the text must be nowhere in the DB
        async with e.db.execute(f"SELECT * FROM {t}") as cur:
            dump += json.dumps([dict(r) for r in await cur.fetchall()], default=str)
    assert "promises" in tables and "theirs" in dump and "mine" in dump
    assert CANARY not in dump and CANARY not in caplog.text


# tz: INV-5
async def test_inv5_an_echo_in_what_or_keywords_is_not_stored(make: Callable[..., Any]) -> None:
    e: Env = await make()
    echo = f"акты будут {CANARY} в пятницу"
    e.verdicts = [
        found(what="x" * 50 + CANARY, keywords=[echo, CANARY.replace(" ", "") * 4, "deck"])
    ]
    (p,) = await e.out(text=echo)
    assert p.keywords == ["deck"] and len(p.what) <= 46
    async with e.db.execute("SELECT * FROM promises") as cur:
        dump = json.dumps([dict(r) for r in await cur.fetchall()], default=str)
    assert CANARY not in dump


@pytest.mark.parametrize(
    "kw",
    [
        {"chat": ChatInfo("group", 9, -9)},  # a group: private chats only
        {"chat": ChatInfo("private", 5, 5, ("boss",))},  # blocklisted
        {"voice_seconds": 3},
        {"text": "  "},
        {"service": True},
    ],
)
# tz: INV-6
async def test_inv6_outgoing_outside_the_policy_is_not_read(
    make: Callable[..., Any], kw: dict[str, Any]
) -> None:
    e: Env = await make(chat_blocklist="boss", group_allowlist="9")
    e.verdicts = [found()]
    assert await e.out(**kw) == [] and e.calls == []


# tz: INV-6
async def test_inv6_archived_chat_is_not_read(make: Callable[..., Any]) -> None:
    async def yes() -> bool:
        return True

    e: Env = await make()
    e.verdicts = [found()]
    assert await e.out(is_archived=yes) == [] and e.calls == []


# tz: INV-7
async def test_inv7_paused_makes_no_detector_call(make: Callable[..., Any]) -> None:
    e: Env = await make()
    e.hub.agent = "paused"
    e.verdicts = [found(), found()]
    assert await e.out() == [] and await e.incoming("x", msg_id=50) == []
    assert e.calls == []


# tz: INV-7
async def test_inv7_paused_right_before_the_call(make: Callable[..., Any]) -> None:
    e: Env = await make()
    e.verdicts = [found()]
    assert e.ingest._promises is not None  # pyright: ignore[reportPrivateUsage]
    e.hub.agent = "paused"  # after the handler's own check, before observe runs
    await e.ingest._promises.observe("mine", "7", "Amal", 1, "x")  # pyright: ignore[reportPrivateUsage]
    assert e.calls == []


@pytest.mark.parametrize(
    "kw",
    [
        {"chat": ChatInfo("group", 9, -9)},  # a group outside the allowlist
        {"chat": ChatInfo("bot", 9, 9)},
        {"chat": ChatInfo("channel", 9, -1009)},
        {"chat": ChatInfo("private", 1, 1, is_self=True)},
        {"chat": ChatInfo("private", 5, 5, ("boss",))},  # blocklisted
        {"service": True},
    ],
    ids=["group", "bot", "channel", "saved", "blocklist", "service"],
)
# tz: INV-6
async def test_inv6_incoming_outside_the_policy_never_reaches_the_detector(
    make: Callable[..., Any], kw: dict[str, Any]
) -> None:
    e: Env = await make(chat_blocklist="boss")
    e.verdicts = [found(), found()]
    assert await e.incoming("акты будут в пятницу", **kw) == [] and e.calls == []
    # control: the spy is live, an allowed chat does reach it
    assert len(await e.incoming("акты будут в пятницу", msg_id=77)) == 1
    assert [d for d, _ in e.calls] == ["theirs"]


# tz: F9-2
async def test_incoming_in_an_allowlisted_group_is_not_read_for_promises(
    make: Callable[..., Any],
) -> None:
    e: Env = await make(group_allowlist="9")
    e.verdicts = [found(), found()]
    assert await e.incoming("акты будут в пятницу", chat=ChatInfo("group", 9, -9)) == []
    assert e.calls == []  # a nudge card would otherwise be proposed into a group
    assert len(await e.incoming("акты будут в пятницу", msg_id=77)) == 1  # private: read


# tz: INV-7
async def test_inv7_paused_while_the_series_is_open_makes_no_detector_call(
    make: Callable[..., Any],
) -> None:
    e: Env = await make()
    e.verdicts = [found()]
    for h in e.tg.handlers:
        await h(msg(text="акты будут в пятницу"))
    e.hub.agent = "paused"  # the user pauses before the series closes
    e.clock.t += 1000
    await e.ingest.close_due()
    assert await e.settle() == [] and e.calls == []
