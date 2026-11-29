"""F23: handoffs between agents (tz-v3 F23-1..F23-3, E2E-10 integration; INV-1, INV-5).

Same fakes as test_errands: scripted model, fake Telegram and calendar, fake clock; no sleeps.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from nod.agent.claude import ClaudeRuntime
from nod.agent.inbox import InboxInput
from nod.agent.triage import TriageResult
from nod.chat_policy import ChatInfo
from nod.handoff import MAX_DEPTH, HandoffBlocked
from nod.live import LiveIngest
from nod.promises import PromiseFound
from nod.schemas import Item, TgSendMessage
from tests.test_agent_support import reply, use
from tests.test_agents_cp4 import _create, _use, builder, draft_json  # pyright: ignore
from tests.test_errands import Env
from tests.test_live import frames_until, msg
from tests.test_phone_api import _login  # pyright: ignore[reportPrivateUsage]
from tests.test_phone_api import make_series as make_series  # fixture re-export
from tests.test_series import Series

ASK = "Давай встретимся в субботу?"


def item(id_: str = "i1", agent: str = "inbox", **kw: Any) -> Item:
    base: dict[str, Any] = {
        "id": id_, "agent_id": agent, "title": "t", "line": "l", "state": "working",
        "was": "w", "now": "n", "updated_at": datetime(2026, 11, 26, tzinfo=UTC),
    }  # fmt: skip
    return Item.model_validate(base | kw)


class Chain(Env):
    """The Env of test_errands with a LiveIngest on top: a message is triaged as scheduling."""

    async def open(self) -> "Chain":
        await super().open()
        self.triaged: list[InboxInput] = []
        self.mono = 0.0

        async def triage(inp: InboxInput) -> TriageResult:
            self.triaged.append(inp)
            return TriageResult(needs_action=True, reason="Alina proposes a meeting",
                                kind="scheduling")  # fmt: skip

        async def detect(*_a: Any) -> PromiseFound:  # never reached: no outgoing message here
            raise AssertionError("detect")

        self.ingest = LiveIngest(
            self.hub, None, ClaudeRuntime(self.client, "m"), triage, None, lambda: self.mono,
            False, detect,
        )  # fmt: skip
        await self.ingest.attach(self.tg)  # builds its own Errands and takes over the hub hooks
        self.errands = self.ingest._errands  # type: ignore[assignment]  # pyright: ignore
        return self

    async def hear(self, text: str) -> None:
        m = msg(chat=ChatInfo("private", 7, 7, ("alina",)), chat_title="Alina",
                sender_name="Alina", msg_id=50, text=text)  # fmt: skip
        for h in self.tg.handlers:
            await h(m)
        self.mono = 1e9
        await self.ingest.close_due()
        await asyncio.gather(*list(self.hub._tasks))  # pyright: ignore[reportPrivateUsage]


@pytest.fixture
async def make() -> AsyncIterator[Callable[..., Any]]:
    envs: list[Env] = []

    async def f(*script: Any, **kw: Any) -> Chain:
        e = await Chain(list(script), **kw).open()
        envs.append(e)
        return e

    yield f
    for e in envs:
        await e.hub.close()
        await e.db.close()


# tz: F23-2
async def test_f23_2_cycle_and_depth_are_blocked_and_leave_no_trace(make: Any) -> None:
    env: Chain = await make()
    h = env.hub.handoffs
    a = item("x", "a")
    b = await h.handoff(a, "b", "multistep", "ctx")
    assert (b.agent_id, b.handed_from_agent, b.chain_step, b.was) == ("b", "a", 2, "ctx")
    assert b.chain_id is not None
    with pytest.raises(HandoffBlocked) as e:
        await h.handoff(b, "a", "scope")  # back to where it came from
    assert e.value.code == "cycle"
    c = await h.handoff(b, "c", "scope")
    d = await h.handoff(c, "d", "scope")
    assert MAX_DEPTH == 3
    with pytest.raises(HandoffBlocked) as e:
        await h.handoff(d, "e", "scope")  # a fourth handoff
    assert e.value.code == "depth"
    with pytest.raises(HandoffBlocked):
        await h.handoff(d, "c", "scope")
    chain = await h.chain(b.chain_id)
    assert chain is not None and [s.agent for s in chain.steps] == ["a", "b", "c", "d"]
    assert env.types().count("agent.handoff") == 3  # the blocked ones were not announced


# tz: F23-3 (INV-1)
async def test_f23_3_handoff_writes_nothing_outside_and_asks_no_tap(make: Any) -> None:
    env: Chain = await make()
    moved = await env.hub.handoffs.handoff(item(), "errands", "multistep")
    assert moved.agent_id == "errands"
    assert env.port.calls == [] and env.cal.calls == []  # no Telegram, no calendar
    assert await env.hub.queue.active() == []  # no card: nothing waits for a tap
    assert not hasattr(env.hub.handoffs, "ports")


async def test_journal_holds_ids_and_codes_only(make: Any) -> None:
    env: Chain = await make()
    async with env.db.execute("PRAGMA table_info(handoffs)") as cur:
        cols = {r["name"] for r in await cur.fetchall()}
    assert cols == {
        "user_id",
        "id",
        "chain_id",
        "from_agent",
        "to_agent",
        "item_id",
        "reason_code",
        "at",
    }  # INV-5: no column for a text


def _agree(sat_end: str = "2026-11-28T17:30:00+05:00") -> list[Any]:
    return [
        reply(use("free_busy", "b", start="2026-11-28T00:00+05:00", end="2026-11-29T00:00+05:00")),
        reply(
            use("propose_message", "a", text="14:00 is taken, how about 16:30?"),
            use("propose_event", "e", title="Alina", start="2026-11-28T16:30:00+05:00",
                end=sat_end),
            use("update_item", "u", title="Meeting with Alina", line="Conflict on Saturday",
                now="Saturday 14:00 is busy.", ask="Offer 16:30 and add it to the calendar?"),
            use("finish", "f", gist="Alina asks for Saturday", proposal="Offer 16:30"),
        ),
    ]  # fmt: skip


# tz: F23-1, E2E-10 (int)
async def test_e2e_10_inbox_to_errands_to_calendar_conflict_to_tap_to_promise(make: Any) -> None:
    env: Chain = await make(*_agree())
    sat = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)  # Sat 14:00 Tashkent
    env.cal.busy_slots = [(sat, sat + timedelta(hours=2))]

    await env.hear(ASK)

    assert len(env.triaged) == 1  # Inbox looked once and handed over
    (it,) = await env.hub.items.by_agent("errands")  # the item is the Errands', not a question
    assert (it.state, it.handed_from_agent, it.chain_step) == ("needs_you", "inbox", 3)
    assert it.chain_id and it.card_id
    (card,) = await env.hub.queue.active()  # one card: the answer with the event, no Inbox card
    assert card.id == it.card_id and card.agent_id == "errands"
    assert [a.kind for a in card.actions] == ["tg.send_message", "cal.create_event"]
    assert [c for c in env.port.calls if c[0] == "send_message"] == []  # nothing out before the tap
    assert [c for c in env.cal.calls if c[0] == "create_event"] == []
    lines = [f["payload"]["line"] for f in env.ws.frames if f["type"] == "agent.handoff"]
    assert lines == ["Inbox handed the task to Errands", "Errands handed the task to Calendar"]
    assert all(
        f["payload"]["item_id"] == it.id and f["payload"]["chain_id"] == it.chain_id
        for f in env.ws.frames if f["type"] == "agent.handoff"
    )  # fmt: skip

    await env.approve(card.id)  # the tap: the executor writes the answer and the event

    assert [c[0] for c in env.port.calls if c[0] == "send_message"] == ["send_message"]
    assert [c[0] for c in env.cal.calls if c[0] == "create_event"] == ["create_event"]
    done = await env.hub.items.get(it.id)
    assert done is not None and done.state == "done" and done.receipt_id
    (p,) = await env.errands.promises.store.all()  # type: ignore[union-attr]
    assert (p.direction, p.chat_id, p.state) == ("mine", "7", "open")
    assert p.due_at == datetime(2026, 11, 28, 11, 30, tzinfo=UTC)  # the event's time
    chain = await env.hub.handoffs.chain(it.chain_id)
    assert chain is not None and chain.item_id == it.id
    assert [s.agent for s in chain.steps] == ["inbox", "errands", "calendar", "promises"]
    assert [s.receipt_id for s in chain.steps] == [None, done.receipt_id, None, None]
    assert all(s.did for s in chain.steps)
    assert ASK not in repr(chain)  # no message text (INV-5)


async def test_paused_inbox_hands_nothing_over(make: Any) -> None:
    env: Chain = await make()
    env.hub.agent = "paused"  # INV-7
    await env.hear(ASK)
    assert env.triaged == [] and await env.hub.items.by_agent("errands") == []
    assert "agent.handoff" not in env.types()


# tz: F23-4 (the phone's Chain screen reads this)
def test_chain_route_gives_steps_without_texts(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    hub: Any = s.client.app.state.hub  # type: ignore[attr-defined]
    call: Any = s.client.portal.call  # pyright: ignore[reportOptionalMemberAccess]
    moved: Item = call(hub.handoffs.handoff, item(), "errands", "multistep")  # pyright: ignore[reportUnknownMemberType]
    got = s.client.get(f"/m/api/chains/{moved.chain_id}")
    assert got.status_code == 200
    body = got.json()
    assert [x["agent"] for x in body["steps"]] == ["inbox", "errands"]
    assert set(body["steps"][0]) == {"n", "agent", "name", "did", "at", "receipt_id"}
    assert s.client.get("/m/api/chains/nope").status_code == 404


# tz: F23-1 (a custom agent takes part by its scope through the same router)
def test_custom_agent_by_scope_is_a_handoff_announced_before_its_card(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    _use(s, builder(draft_json())[0], lambda: aid)
    aid = _create(s)
    with s.ws() as ws:
        ws.receive_json()
        s.deliver(msg(msg_id=1, text="сколько стоит лендинг?"))
        s.clock.t = 30
        s.close()
        frames = frames_until(ws, "card.new")
    types = [f["type"] for f in frames]
    assert types.count("agent.handoff") == 1 and types.index("agent.handoff") < types.index(
        "card.new"
    )
    got = next(f["payload"] for f in frames if f["type"] == "agent.handoff")
    assert (got["from"], got["to"]) == ("inbox", aid)
    assert s.client.get(f"/m/api/chains/{got['chain_id']}").json()["steps"][1]["agent"] == aid
    assert s.tg.sent == []  # INV-1: still only a card


# tz: F23-1 (a stale Inbox answer must not stay next to the Errands' proposal)
async def test_errands_taking_a_chat_withdraws_its_pending_inbox_cards(make: Any) -> None:
    env: Chain = await make(*_agree())

    async def inbox_card(chat_id: str) -> None:
        send = TgSendMessage(kind="tg.send_message", chat_id=chat_id, chat_title="X", text="Tue?")
        await env.ingest._card("incoming", "X", "g", "p", "Tue?", [send])  # pyright: ignore

    await inbox_card("7")
    await inbox_card("8")
    before = {c.id: getattr(c.actions[0], "chat_id", "") for c in await env.hub.queue.active()}
    await env.hear(ASK)

    (it,) = await env.hub.items.by_agent("errands")
    left = {c.id: c for c in await env.hub.queue.active()}
    stale = next(i for i, ch in before.items() if ch == "7")
    other = next(i for i, ch in before.items() if ch == "8")
    assert stale not in left  # skipped, not pending
    assert left[other].status == "pending"
    assert it.card_id in left and left[it.card_id].agent_id == "errands"
    assert [c for c in env.port.calls if c[0] == "send_message"] == []
