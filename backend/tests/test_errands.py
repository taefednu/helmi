"""CP2 C5: the errands agent end to end on fakes (tz-v2 F7-1..F7-5, F17-1; INV-1/5/6/7).

Scripted model (ClaudeRuntime over FakeClient, so tool validation runs), fake Telegram, fake
calendar, fake clock. Nothing here sleeps or touches a network.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.agent.claude import ClaudeRuntime
from nod.agent.errands import ErrandsAgent
from nod.agent.inbox import SeriesItem
from nod.agent.triage import VoiceRoute
from nod.chat_policy import ChatInfo
from nod.db import OWNER_ID, UserDb, open_db
from nod.errands import Errand, Errands
from nod.executor import Ports
from nod.gateway import Conn, Hub
from nod.queue import Queue
from nod.schemas import AudioStartPayload, Card, Item, client_event_adapter
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_agent_support import FakeClient, FakeReader, reply, use

CANARY = "CANARY-9d41"
T0 = datetime(2026, 11, 26, 6, 30, tzinfo=UTC)  # Thu 11:30 Tashkent
ROUTE = VoiceRoute(kind="errand", counterpart="Alina", goal="agree on Saturday")


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


class FakeWs:
    def __init__(self) -> None:
        self.frames: list[dict[str, Any]] = []

    async def send_text(self, s: str) -> None:
        self.frames.append(json.loads(s))


class Env:
    def __init__(self, script: list[Any], **kw: Any) -> None:
        self.settings = Settings(_env_file=None, NOD_MODE="mock", NOD_UNDO_SECONDS=0, **kw)  # type: ignore[call-arg]
        self.clock = Clock()
        self.client = FakeClient(*script)
        self.tg, self.port, self.cal = FakeTg(), FakeTelegram(), FakeCalendar()
        self.tg.dialogs = [("7", "Alina"), ("8", "Rustam")]
        self.tg.infos = {"7": ChatInfo("private", 7, 7, ("alina",)), "8": ChatInfo("private", 8, 8)}
        self.ws = FakeWs()
        self.locks: dict[str, asyncio.Lock] = {}

    async def open(self) -> "Env":
        self.db = await open_db(":memory:")
        self.hub = Hub(
            UserDb(self.db, OWNER_ID),
            Queue(UserDb(self.db, OWNER_ID), 120),
            Ports(self.port, self.cal),
            self.settings,
            self.clock,
        )
        self.hub._clients.add(Conn(self.ws))  # type: ignore[arg-type]  # pyright: ignore
        agent = ErrandsAgent(
            ClaudeRuntime(self.client, "m"), FakeReader(), self.cal.busy, self.settings,
            self.clock, "",
        )  # fmt: skip
        self.errands = Errands(
            self.hub,
            agent,
            self.tg,
            self.settings,
            lambda c: self.locks.setdefault(c, asyncio.Lock()),
        )
        return self

    def types(self) -> list[str]:
        return [f["type"] for f in self.ws.frames]

    async def item(self, item_id: str | None = None) -> Item:
        items = await self.hub.items.by_agent("errands")
        return items[-1] if item_id is None else next(i for i in items if i.id == item_id)

    async def approve(self, card_id: str) -> None:
        card = await self.hub.queue.get(card_id)
        assert card is not None
        await self.hub.decide(card_id, "approve", card.version)
        await asyncio.sleep(0)
        await self.hub.run_due()
        await asyncio.gather(*list(self.hub._tasks))  # pyright: ignore[reportPrivateUsage]

    async def waiting(self, n: int, since: datetime) -> list[Errand]:
        """Errands that already wrote and wait for an answer since ``since``."""
        out: list[Errand] = []
        for i in range(n):
            it = Item.model_validate(
                {"id": f"i{i}", "agent_id": "errands", "title": "t", "with": "Alina", "line": "l",
                 "state": "waiting", "was": "w", "now": "n", "updated_at": since}
            )  # fmt: skip
            e = Errand(f"i{i}", "7", "Alina", "agree")
            await self.hub.items.upsert(it)
            await self.errands.store.add(e)
            await self.errands.store.start_waiting(e.item_id, since)
            out.append(e)
        return out


@pytest.fixture
async def make() -> AsyncIterator[Any]:
    envs: list[Env] = []

    async def f(*script: Any, **kw: Any) -> Env:
        e = await Env(list(script), **kw).open()
        envs.append(e)
        return e

    yield f
    for e in envs:
        await e.hub.close()
        await e.db.close()


def first_message(text: str = "Alina, are you free Saturday?") -> list[Any]:
    return [
        reply(
            use("propose_message", "a", text=text),
            use("update_item", "u", title="Meeting with Alina on Saturday", line="Waiting for you",
                was="You asked to agree on Saturday.", now="I drafted the first message.",
                ask="Write to Alina?"),
            use("finish", "f", gist="First message to Alina", proposal="Send it"),
        )
    ]  # fmt: skip


async def test_f7_1_voice_errand_makes_item_and_first_message_card(make: Any) -> None:
    env: Env = await make(*first_message())
    await env.errands.start(ROUTE)
    it = await env.item()
    assert (it.state, it.with_, it.ask, it.agent_id) == (
        "needs_you",
        "Alina",
        "Write to Alina?",
        "errands",
    )
    assert it.card_id is not None
    card = await env.hub.queue.get(it.card_id)
    assert card is not None and card.status == "pending" and card.agent_id == "errands"
    assert [a.kind for a in card.actions] == ["tg.send_message"]
    assert card.actions[0].chat_id == "7"  # type: ignore[union-attr]
    assert [c for c in env.port.calls if c[0].startswith("send")] == []  # nothing sent by itself
    assert {"item.upsert", "agents", "card.new"} <= set(env.types())

    await env.approve(card.id)  # the tap: the executor writes, the item follows
    it = await env.item()
    assert it.state == "waiting" and it.receipt_id and it.card_id is None
    assert "11:30" in it.line  # local time (Tashkent), not UTC 06:30
    assert [c[0] for c in env.port.calls if c[0].startswith("send")] == ["send_message"]


async def test_f7_1_unknown_and_ambiguous_counterpart_fail_the_item_not_guess(make: Any) -> None:
    env: Env = await make()
    await env.errands.start(ROUTE.model_copy(update={"counterpart": "Nobody"}))
    env.tg.dialogs = [("7", "Alina K"), ("9", "Alina M")]
    env.tg.infos["9"] = ChatInfo("private", 9, 9)
    await env.errands.start(ROUTE)  # two chats fit "Alina": never pick one silently
    items = await env.hub.items.by_agent("errands")
    assert [i.state for i in items] == ["failed", "failed"]
    assert "Nobody" in items[0].line and "Alina" in items[1].line
    assert env.client.messages.calls == [] and env.port.calls == []


async def test_f7_2_reply_makes_needs_you_with_proposal_and_stores_no_raw_text(
    make: Any, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env: Env = await make(
        *first_message(),
        reply(
            use("propose_message", "a", text="Saturday works, 14:00?"),
            use("update_item", "u", now="Alina can do Saturday.", ask="Confirm Saturday 14:00?",
                line="Alina answered, needs you"),
            use("finish", "f", gist="Alina answered", proposal="Confirm"),
        ),
    )  # fmt: skip
    await env.errands.start(ROUTE)
    first = await env.item()
    assert first.card_id
    await env.approve(first.card_id)
    e = await env.errands.open_for("7")
    assert e is not None
    await env.errands.on_reply(e, [SeriesItem("text", f"Saturday, {CANARY}")])
    it = await env.item()
    assert it.state == "needs_you" and it.ask == "Confirm Saturday 14:00?" and it.card_id
    assert it.card_id != first.card_id
    dump = ""
    for table in ("items", "errands", "nudges"):
        async with env.db.execute(f"SELECT * FROM {table}") as cur:
            dump += str([tuple(r) for r in await cur.fetchall()])
    assert CANARY not in dump and CANARY not in caplog.text  # INV-5
    assert CANARY in env.client.messages.calls[-1]["messages"][0]["content"]  # the agent saw it


async def test_f7_3_calendar_conflict_proposes_free_slot_and_event_in_one_card(make: Any) -> None:
    sat = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)  # Sat 14:00 Tashkent
    env: Env = await make(
        *first_message(),
        reply(
            use("free_busy", "b", start="2026-11-28T00:00+05:00", end="2026-11-29T00:00+05:00"),
        ),
        reply(
            use("propose_message", "a", text="14:00 is taken, how about 16:30?"),
            use("propose_event", "e", title="Alina", start="2026-11-28T16:30:00+05:00",
                end="2026-11-28T17:30:00+05:00"),
            use("update_item", "u", now="Alina offers Sat 14:00, but you are busy.",
                ask="Offer 16:30 and add it to the calendar?"),
            use("finish", "f", gist="Conflict on Saturday", proposal="Offer 16:30"),
        ),
    )  # fmt: skip
    env.cal.busy_slots = [(sat, sat + timedelta(hours=2))]
    await env.errands.start(ROUTE)
    await env.approve((await env.item()).card_id or "")
    e = await env.errands.open_for("7")
    assert e is not None
    await env.errands.on_reply(e, [SeriesItem("text", "Saturday 14:00?")])
    it = await env.item()
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None and [a.kind for a in card.actions] == [
        "tg.send_message",
        "cal.create_event",
    ]
    assert ("busy" in [c[0] for c in env.cal.calls]) and it.ask.startswith("Offer 16:30")  # type: ignore[union-attr]
    await env.approve(card.id)  # one tap: the message and the event
    (_, args) = next(c for c in env.cal.calls if c[0] == "create_event")
    assert args[1].astimezone(UTC).hour == 11 and args[1].minute == 30  # 16:30 Tashkent
    assert (await env.item()).state == "done"
    assert len([c for c in env.port.calls if c[0] == "send_message"]) == 2


async def test_f7_4_hold_and_say_it_differently_rewrites_the_same_card(make: Any) -> None:
    env: Env = await make(
        *first_message(),
        reply(
            use("propose_message", "a", text="How about Sunday instead?"),
            use("finish", "f", gist="Offer Sunday", proposal="Offer Sunday"),
        ),
    )
    await env.errands.start(ROUTE)
    it = await env.item()
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None
    await env.errands.reword(it.id, "offer Sunday")
    after = await env.hub.queue.get(card.id)
    assert after is not None and after.status == "pending" and after.version > card.version
    assert after.actions[0].text == "How about Sunday instead?"  # type: ignore[union-attr]
    now = await env.item()
    assert now.card_id == card.id and now.state == "needs_you"
    assert "offer Sunday" in env.client.messages.calls[-1]["messages"][0]["content"]


async def test_f7_4_audio_start_agent_with_item_id_reaches_the_errands_hook(make: Any) -> None:
    env: Env = await make()
    got: list[tuple[str, bytes]] = []

    async def voice(item_id: str, pcm: bytes) -> None:
        got.append((item_id, pcm))

    env.hub.agent_voice = voice
    env.hub.ingest = object()  # type: ignore[assignment]
    conn = Conn(env.ws)  # type: ignore[arg-type]
    p = AudioStartPayload(purpose="agent", agent_id="errands", item_id="i1", sample_rate=16000)
    await env.hub._audio_start(conn, p)  # pyright: ignore[reportPrivateUsage]
    await env.hub._pcm(conn, b"\x00\x01")  # pyright: ignore[reportPrivateUsage]
    await env.hub._audio_end(conn)  # pyright: ignore[reportPrivateUsage]
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
    assert got == [("i1", b"\x00\x01")]
    bad = AudioStartPayload(purpose="agent", agent_id="errands", sample_rate=16000)
    await env.hub._audio_start(conn, bad)  # pyright: ignore[reportPrivateUsage]
    assert env.ws.frames[-1]["type"] == "error" and conn.audio is None


def nudge_script(n: int) -> list[Any]:
    return [
        reply(
            use("propose_message", f"p{i}", text="Hi, any news?"),
            use("finish", f"f{i}", gist="No answer for a day", proposal="Remind them"),
        )
        for i in range(n)
    ]


async def test_f7_5_silence_over_24h_makes_one_remind_card(make: Any) -> None:
    env: Env = await make(*nudge_script(2))
    (e,) = await env.waiting(1, T0)
    env.clock.t = T0 + timedelta(hours=23)
    await env.hub.expire_once()
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
    assert (await env.hub.queue.active()) == []
    env.clock.t = T0 + timedelta(hours=25)
    await env.hub.expire_once()
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
    (card,) = await env.hub.queue.active()
    assert card.source == "proactive" and card.agent_id == "errands"
    it = await env.item(e.item_id)
    assert it.state == "needs_you" and it.ask == "Remind them now?" and it.card_id == card.id
    await env.hub.expire_once()
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
    assert len(await env.hub.queue.active()) == 1


async def test_f17_1_at_most_three_nudges_a_day_then_next_local_day(make: Any) -> None:
    env: Env = await make(*nudge_script(4))
    await env.waiting(4, T0)
    env.clock.t = T0 + timedelta(hours=25)  # Fri 12:30 Tashkent
    await env.errands.tick()
    await env.errands.tick()
    assert len(await env.hub.queue.active()) == 3
    env.clock.t += timedelta(hours=12)  # Sat 00:30 Tashkent: a new local day
    await env.errands.tick()
    assert len(await env.hub.queue.active()) == 4


async def test_failed_agent_run_does_not_refire_or_count(make: Any) -> None:
    env: Env = await make(reply(), reply(), reply())  # no tool use: the runtime raises no_finish
    await env.waiting(1, T0)
    env.clock.t = T0 + timedelta(hours=25)
    await env.errands.tick()
    await env.errands.tick()
    assert len(env.client.messages.calls) == 1  # one try, not one per tick
    assert await env.errands.store.nudges_on("2026-11-27") == 0
    assert (await env.item("i0")).state == "failed"


async def test_inv6_excluded_chat_is_not_an_errand(make: Any) -> None:
    env: Env = await make(NOD_CHAT_BLOCKLIST="7")
    await env.errands.start(ROUTE)
    (it,) = await env.hub.items.by_agent("errands")
    assert it.state == "failed" and env.client.messages.calls == []


async def test_inv7_pause_stops_errands_and_nudges(make: Any) -> None:
    env: Env = await make(*first_message())
    await env.waiting(1, T0)
    env.hub.agent = "paused"
    await env.errands.start(ROUTE)
    env.clock.t = T0 + timedelta(hours=30)
    await env.errands.tick()
    assert env.client.messages.calls == []
    assert len(await env.hub.items.by_agent("errands")) == 1  # only the seeded one


def test_card_agent_id_is_errands_on_the_wire() -> None:
    assert "agent_id" in Card.model_fields


async def test_skipped_or_expired_card_returns_the_item_to_waiting(make: Any) -> None:
    env: Env = await make(*first_message(), *first_message())
    for end in ("skip", "expire"):
        await env.errands.start(ROUTE)
        it = await env.item()
        card = await env.hub.queue.get(it.card_id or "")
        assert card is not None and it.state == "needs_you"
        n = len(env.ws.frames)
        if end == "skip":
            await env.hub.decide(card.id, "skip", card.version)
        else:
            env.clock.t += timedelta(hours=3)
            await env.hub.expire_once()
        back = await env.item(it.id)
        assert back.state == "waiting" and back.card_id is None and back.now == it.now
        assert back.ask == "Remind them now?"
        assert "item.upsert" in env.types()[n:]


async def test_waiting_item_after_send_and_after_no_proposal_has_the_remind_ask(make: Any) -> None:
    env: Env = await make(
        *first_message(),
        reply(
            use("update_item", "u", line="Quiet", now="No news.", state="waiting"),
            use("finish", "f", gist="", proposal=""),
        ),
    )
    await env.errands.start(ROUTE)
    await env.approve((await env.item()).card_id or "")
    it = await env.item()
    assert it.state == "waiting" and it.ask == "Remind them now?"
    (e,) = [await env.errands.store.get(it.id)]
    assert e is not None
    await env.errands.on_reply(e, [])
    assert (await env.item()).ask == "Remind them now?"


async def act(env: Env, item_id: str) -> None:
    ev = client_event_adapter.validate_json(
        json.dumps({"type": "item.act", "payload": {"item_id": item_id}})
    )
    await env.hub._handle(Conn(env.ws), ev.type, ev.payload)  # type: ignore[arg-type]  # pyright: ignore
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]


async def test_item_act_reminds_without_counting_toward_the_nudge_cap(make: Any) -> None:
    env: Env = await make(*nudge_script(4))
    await env.waiting(4, T0)
    for i in range(4):  # more than the cap of 3 a day: manual taps are not nudges
        await act(env, f"i{i}")
    it = await env.item("i3")
    assert it.state == "needs_you" and it.card_id is not None and it.ask == "Remind them now?"
    assert len(await env.hub.queue.active()) == 4
    assert await env.errands.store.nudges_on("2026-11-26") == 0
    env.clock.t = T0 + timedelta(hours=25)
    await env.errands.tick()  # the tap counts as the reminder: no automatic one on top
    assert len(env.client.messages.calls) == 4


async def test_item_act_unknown_paused_and_item_with_card_are_refused(make: Any) -> None:
    env: Env = await make(*nudge_script(1))
    await env.waiting(1, T0)
    await act(env, "nope")
    assert env.ws.frames[-1]["payload"]["code"] == "unknown_item"
    env.hub.agent = "paused"
    await act(env, "i0")
    assert env.ws.frames[-1]["payload"]["code"] == "bad_request"
    assert env.ws.frames[-1]["payload"]["message"] == "paused"
    assert env.client.messages.calls == []
    env.hub.agent = "live"
    await act(env, "i0")
    n = len(env.client.messages.calls)
    await act(env, "i0")  # the card exists now: nothing to start
    assert len(env.client.messages.calls) == n == 1
    assert env.ws.frames[-1]["payload"]["code"] == "bad_request"


async def test_errand_chat_lookup_follows_the_f27_rules(make: Any) -> None:
    """Mode "only selected" with nothing selected: a private chat is not offered (the old list
    projection would still return it)."""
    e = await make()
    assert await e.errands._find("Alina") == [("7", "Alina")]  # pyright: ignore[reportPrivateUsage]
    await e.hub.rules.set_privacy("only_selected", [])
    assert await e.errands._find("Alina") == []  # pyright: ignore[reportPrivateUsage]
