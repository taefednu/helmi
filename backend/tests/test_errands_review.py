# ruff: noqa: F811  # the `make` fixture is imported from test_errands
"""CP2 gate review fixes for errands / gateway / executor (red-first, one test per finding)."""

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from nod.gateway import Conn
from nod.schemas import Item, client_event_adapter, utf16_len
from tests.test_agent_support import reply, use
from tests.test_errands import ROUTE, T0, Env, first_message, make, nudge_script  # noqa: F401  # pyright: ignore[reportUnusedImport]


async def test_reword_without_draft_returns_card_to_pending(make: Any) -> None:
    env = await make(*first_message(), reply(use("finish", "f", gist="nothing", proposal="ok")))
    await env.errands.start(ROUTE)
    it = await env.item()
    await env.errands.reword(it.id, "never mind")
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None and card.status == "pending"


async def test_nudge_card_makes_item_needs_you_and_recurs_after_skip(make: Any) -> None:
    env = await make(*nudge_script(2))
    notified: list[str] = []

    async def spy(item: Any) -> None:
        notified.append(item.id)

    env.hub.notify_item = spy
    (e,) = await env.waiting(1, T0)
    env.clock.t = T0 + timedelta(hours=25)
    await env.hub.tick()
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
    it = await env.item()
    assert it.state == "needs_you" and notified == [e.item_id]
    assert [t.needs_you for t in await env.hub.agent_tiles() if t.id == "errands"] == [1]
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None
    await env.hub.decide(card.id, "skip", card.version)
    assert (await env.item()).state == "waiting"
    env.clock.t += timedelta(hours=25)
    assert [
        x.item_id for x in await env.errands.store.silent_since(env.clock.t - timedelta(hours=24))
    ] == [e.item_id]


def test_item_fields_count_utf16_like_zod() -> None:
    base: dict[str, Any] = {
        "id": "i", "agent_id": "errands", "title": "t", "state": "working",
        "was": "w", "now": "n", "updated_at": T0,
    }  # fmt: skip
    Item.model_validate({**base, "line": "x" * 44 + "👍"})  # 46 units
    with pytest.raises(ValidationError):
        Item.model_validate({**base, "line": "x" * 45 + "👍"})  # 47 units: zod would reject
    with pytest.raises(ValidationError):
        Item.model_validate({**base, "with": "x" * 19 + "👍"})


async def test_errand_line_with_emoji_is_cut_to_a_valid_item(make: Any) -> None:
    line = "x" * 44 + "👍"  # the agent's update_item accepts it (46 units)
    env = await make(
        reply(
            use("propose_message", "a", text="Hi"),
            use("update_item", "u", line=line, title="y" * 45 + "z"),
            use("finish", "f", gist="g", proposal="Send it"),
        )
    )
    await env.errands.start(ROUTE)
    it = await env.item()
    assert "👍" not in it.line and utf16_len(it.line) <= 46


async def test_failed_card_error_names_fit_utf16() -> None:
    from nod.executor import _send_failed  # pyright: ignore[reportPrivateUsage]
    from nod.settings import get_settings

    err = _send_failed(get_settings(), "x" * 22 + "👍👍👍")
    assert utf16_len(err) <= 80 and "👍" not in err


async def _send_fails(make: Any, exc: Exception) -> Item:
    env = await make(*first_message())
    await env.errands.start(ROUTE)

    async def boom(*_a: Any) -> int:
        raise exc

    env.port.send_message = boom
    it = await env.item()
    await env.approve(it.card_id)
    return await env.item()


async def test_send_timeout_leaves_no_dead_card_id_and_offers_remind(make: Any) -> None:
    it = await _send_fails(make, TimeoutError())  # may have gone out: no retry on the card
    assert it.state == "failed" and it.card_id is None and it.ask == "Remind them now?"


async def test_retryable_send_failure_keeps_the_card_id(make: Any) -> None:
    it = await _send_fails(make, RuntimeError("net"))
    assert it.state == "failed" and it.card_id is not None and it.ask is None


async def test_two_concurrent_reminds_make_one_run(make: Any) -> None:
    env: Env = await make(*nudge_script(2))
    (e,) = await env.waiting(1, T0)
    a, b = await asyncio.gather(env.errands.remind(e.item_id), env.errands.remind(e.item_id))
    assert sorted([bool(a), bool(b)]) == [False, True]
    assert len(await env.hub.queue.active()) == 1 and len(env.client.messages.calls) == 1


async def test_paused_agent_audio_is_refused_at_start(make: Any) -> None:
    env: Env = await make()
    env.hub.agent = "paused"
    env.hub.ingest = object()  # type: ignore[assignment]  # only presence is checked here
    ev = client_event_adapter.validate_json(
        '{"type":"audio.start","payload":{"purpose":"agent","item_id":"i0","sample_rate":16000}}'
    )
    await env.hub._handle(Conn(env.ws), ev.type, ev.payload)  # type: ignore[arg-type]  # pyright: ignore
    assert env.ws.frames[-1]["payload"] == {"code": "bad_request", "message": "paused"}


async def test_item_of_a_card_lost_while_executing_is_failed_on_startup(make: Any) -> None:
    env: Env = await make(*first_message())
    await env.errands.start(ROUTE)
    it = await env.item()
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None
    await env.hub.queue.decide(card.id, "approve", card.version, env.clock())
    assert await env.hub.queue.mark_executing(card.id, env.clock()) is not None
    _, lost = await env.hub.queue.recover(env.clock())  # the process died mid-send
    assert lost == [card.id]
    await env.hub.settle_lost(lost)
    it = await env.item()
    assert it.state == "failed" and it.card_id is None and it.ask == "Remind them now?"


async def test_expire_once_does_not_wait_for_the_tick(make: Any) -> None:
    env: Env = await make()
    gate, started = asyncio.Event(), asyncio.Event()

    async def slow() -> None:
        started.set()
        await gate.wait()

    env.hub.tick = slow
    await asyncio.wait_for(env.hub.expire_once(), 1)  # returns while the tick is still running
    await asyncio.wait_for(started.wait(), 1)
    assert not gate.is_set()
    gate.set()


async def test_ticks_are_single_flight(make: Any) -> None:
    env: Env = await make()
    gate = asyncio.Event()
    calls: list[int] = []

    async def slow() -> None:
        calls.append(1)
        await gate.wait()

    env.hub.tick = slow
    await env.hub.expire_once()
    await env.hub.expire_once()  # the first tick is still running
    await asyncio.sleep(0)
    assert calls == [1]
    gate.set()


async def test_concurrent_ticks_keep_the_daily_cap(make: Any) -> None:
    env: Env = await make(*nudge_script(3), NOD_NUDGES_PER_DAY=1)
    await env.waiting(3, T0)
    env.clock.t = T0 + timedelta(hours=25)
    await asyncio.gather(*(env.errands.tick() for _ in range(3)))
    assert len(await env.hub.queue.active()) == 1
    assert await env.errands.store.nudges_on("2026-11-27") == 1


async def test_errand_run_broadcasts_agent_steps_in_ui_lang(make: Any) -> None:
    env: Env = await make(*first_message())
    await env.errands.start(ROUTE)
    steps = [f["payload"]["text"] for f in env.ws.frames if f["type"] == "agent.step"]
    assert steps == ["Drafting a message"]
    cid = (await env.item()).card_id
    assert [f["payload"]["card_id"] for f in env.ws.frames if f["type"] == "agent.step"] == [cid]


def test_step_text_follows_language_and_fits() -> None:
    from nod.agent.steps import step_text

    assert step_text("ru", "calendar") == "Смотрю календарь"
    assert step_text("en", "some long unknown phrase that goes past the budget").endswith("…")
    assert utf16_len(step_text("en", "x" * 99)) <= 32


async def _sent_item(e: Env) -> Item:
    await e.errands.start(ROUTE)
    await e.approve((await e.item()).card_id or "")
    return await e.item()


async def test_waiting_phrase_states_only_what_is_known_about_reading(make: Any) -> None:
    a: Env = await make(*first_message())
    a.tg.read_max["7"] = 0  # Telegram says: not read
    it = await _sent_item(a)
    assert it.now == "I wrote to Alina at 11:30. Not read yet." and "not read yet" in it.line

    b: Env = await make(*first_message())
    b.tg.read_fails = True  # unknown: no read clause at all
    it = await _sent_item(b)
    assert it.now == "I wrote to Alina at 11:30." and it.line == "Wrote at 11:30"


async def test_receipt_read_is_filled_on_get(make: Any) -> None:
    a: Env = await make(*first_message())
    it = await _sent_item(a)
    rec = await a.hub.receipts.get(it.receipt_id or "")
    assert rec is not None and rec.read is None
    assert (await a.hub.with_read(rec)).read is False
    a.tg.read_max["7"] = int(rec.ref)  # the other side read it
    assert (await a.hub.with_read(rec)).read is True
    a.tg.read_fails = True
    assert (await a.hub.with_read(rec)).read is None


# tz: INV-7
async def test_paused_reword_makes_no_llm_call(make: Any) -> None:
    a: Env = await make(*first_message(), reply(use("finish", "f", gist="g", proposal="p")))
    await a.errands.start(ROUTE)
    calls = len(a.client.messages.calls)
    a.hub.agent = "paused"
    await a.errands.reword((await a.item()).id, "offer Sunday")
    assert len(a.client.messages.calls) == calls


def test_system_phrases_follow_the_language() -> None:
    from nod.phrases import PHRASES, t

    assert PHRASES["en"].keys() == PHRASES["ru"].keys()
    assert t("ru", "agent_failed", code="timeout") == "Агент: timeout"
    assert t("en", "agent_failed", code="timeout") == "Agent: timeout"


# tz: INV-7
async def test_pause_mid_tick(make: Any) -> None:
    env: Env = await make(*nudge_script(3))
    await env.waiting(3, T0)
    env.clock.t = T0 + timedelta(hours=25)
    real = env.errands._agent.run  # pyright: ignore[reportPrivateUsage]

    async def run(*a: Any, **k: Any) -> Any:
        out = await real(*a, **k)
        env.hub.agent = "paused"  # user pauses while the first nudge runs
        return out

    env.errands._agent.run = run  # type: ignore[method-assign]  # pyright: ignore[reportPrivateUsage]
    await env.errands.tick()
    assert len(env.client.messages.calls) == 1


# tz: INV-7
async def test_pause_while_start_waits_for_lock(make: Any) -> None:
    env: Env = await make(*first_message())
    lock = env.locks.setdefault("7", asyncio.Lock())
    await lock.acquire()
    t = asyncio.create_task(env.errands.start(ROUTE))
    await asyncio.sleep(0.05)
    env.hub.agent = "paused"
    lock.release()
    await t
    assert env.client.messages.calls == []
