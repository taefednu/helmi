"""Pause = the AI reads nothing (decision 26.11); Resume -> one catch-up card; a stale pending
card is retired when the whole thought no longer needs it (CP1 1.12). Nothing here sleeps."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from nod.adapters.tg_client import RecentMessage
from nod.agent.inbox import InboxInput
from nod.agent.runtime import Draft, StepHook
from nod.live import CATCH_UP_FROM, CATCH_UP_READ_MAX, THOUGHT_KEEP
from nod.queue import DecideResult
from tests.test_live import FakeStt, frames_until, msg
from tests.test_series import Series, quiet
from tests.test_series import make_series as make_series  # fixture re-export


def set_agent(ws: Any, state: str) -> list[dict[str, Any]]:
    """Sends ``agent.set`` and returns every frame up to the answer to a ping (status skipped)."""
    ws.send_json({"type": "agent.set", "payload": {"state": state}})
    ws.send_json({"type": "ping", "payload": {}})
    return frames_until(ws, "pong")[:-1]


def decide(env: Series, card: dict[str, Any], what: str) -> int:
    return env.client.post(
        f"/api/cards/{card['id']}/{what}?token={env.token}", json={"version": card["version"]}
    ).status_code


def test_paused_ai_sees_nothing_and_only_counts(make_series: Callable[..., Series]) -> None:
    env = make_series(FakeStt())
    downloads: list[int] = []

    async def audio() -> bytes:
        downloads.append(1)
        return b"ogg"

    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        env.deliver(msg(msg_id=1, text="first"))
        env.deliver(msg(msg_id=2, text="", voice_seconds=5, voice_bytes=3, download_voice=audio))
        env.deliver(msg(msg_id=3, text="cap", photo=True))
        env.deliver(msg(msg_id=4, text="  "))  # nothing to read: not counted
        env.clock.t = 100
        env.close()
        assert quiet(ws) == []
    assert env.ingest._missed == {"7": 3}  # pyright: ignore[reportPrivateUsage]
    assert env.ingest._open == {}  # pyright: ignore[reportPrivateUsage]
    assert env.rt.users == [] and env.triaged == [] and env.stt is not None
    assert env.stt.calls == [] and downloads == [] and env.tg.lookups == []
    assert env.tg.photo_calls == [] and env.queue() == []


def test_a_series_open_when_paused_is_only_counted(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(msg_id=1, text="a"))
        env.deliver(msg(msg_id=2, text="b"))
        set_agent(ws, "paused")
        env.clock.t = 100
        env.close()
    assert env.ingest._missed == {"7": 2}  # pyright: ignore[reportPrivateUsage]
    assert env.rt.users == [] and env.triaged == [] and env.queue() == []


def test_resume_with_nothing_missed_makes_no_card(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        assert set_agent(ws, "live") == []
    assert env.queue() == []


def test_resume_makes_one_catch_up_card_even_after_two_pauses(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        env.deliver(msg(msg_id=1))
        env.deliver(msg(msg_id=2))
        (new,) = [f for f in set_agent(ws, "live") if f["type"] == "card.new"]
        card = new["payload"]
        assert card["source"] == "catch_up" and card["from"] == CATCH_UP_FROM
        assert card["actions"] == [] and "2 messages" in card["gist"]
        set_agent(ws, "paused")
        env.deliver(msg(msg_id=3))
        upd = [f for f in set_agent(ws, "live") if f["type"] == "card.update"]
        assert upd[-1]["payload"]["id"] == card["id"] and "3 messages" in upd[-1]["payload"]["gist"]
    assert len(env.queue()) == 1
    assert env.rt.users == [] and env.tg.lookups == [] and env.tg.sent == []


def test_tap_reads_the_missed_messages_and_runs_them_as_series(
    make_series: Callable[..., Series], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def boom(*_: Any, **__: Any) -> None:
        raise AssertionError("catch-up must not reach the executor")

    monkeypatch.setattr("nod.gateway.execute", boom)
    env = make_series()
    env.tg.history["7"] = [
        RecentMessage("Amal", "older", False, 10),
        RecentMessage("Amal", "first", False, 11),
        RecentMessage("Me", "mine", True, 12),
        RecentMessage("Amal", "second", False, 13),
        RecentMessage("Amal", "after resume", False, 14),  # not missed: came after Resume
    ]
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        for i in (11, 12, 13):
            env.deliver(msg(msg_id=i))
        (new,) = [f for f in set_agent(ws, "live") if f["type"] == "card.new"]
        assert env.tg.lookups == []  # nothing read until the tap
        assert decide(env, new["payload"], "approve") == 202
        got = frames_until(ws, "card.new")
        reply = got[-1]["payload"]
        assert reply["source"] == "incoming" and reply["actions"][0]["kind"] == "tg.send_message"
        assert [u["payload"]["status"] for u in got if u["type"] == "card.update"] == ["skipped"]
    (inp,) = env.triaged
    # exactly the missed ids 11..13 ("older" and "after resume" are outside), mine is not an item
    assert [i.text for i in inp.items] == ["first", "second"]
    assert env.tg.range_calls == [("7", 11, 13, CATCH_UP_READ_MAX)]
    assert reply["actions"][0]["reply_to"] == 13  # the last read message, not the last in chat
    assert [c["id"] for c in env.queue()] == [reply["id"]]
    assert env.tg.sent == []


def test_double_tap_reads_nothing(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.tg.history["7"] = [RecentMessage("Amal", "x", False)]
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        env.deliver(msg())
        (new,) = [f for f in set_agent(ws, "live") if f["type"] == "card.new"]
        assert decide(env, new["payload"], "skip") == 200
        assert quiet(ws) == ["card.update"]
    assert env.tg.lookups == [] and env.rt.users == [] and env.triaged == []
    assert env.queue() == [] and env.ingest._missed == {}  # pyright: ignore[reportPrivateUsage]
    assert env.ingest._span == {}  # pyright: ignore[reportPrivateUsage]


def test_tap_while_paused_again_reads_nothing(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.tg.history["7"] = [RecentMessage("Amal", "x", False, 1)]
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        env.deliver(msg(msg_id=1))
        (new,) = [f for f in set_agent(ws, "live") if f["type"] == "card.new"]
        set_agent(ws, "paused")
        assert decide(env, new["payload"], "approve") == 409
    assert env.tg.lookups == [] and env.tg.range_calls == [] and env.triaged == []
    (card,) = env.queue()
    assert card["status"] == "pending" and env.ingest._missed == {"7": 1}  # pyright: ignore[reportPrivateUsage]


def test_clear_queue_forgets_what_was_missed(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        env.deliver(msg(msg_id=1))
        set_agent(ws, "live")
        ws.send_json({"type": "queue.clear", "payload": {}})
        ws.send_json({"type": "ping", "payload": {}})
        frames_until(ws, "pong")
    assert env.queue() == []
    assert env.ingest._missed == {} and env.ingest._span == {}  # pyright: ignore[reportPrivateUsage]


def test_expired_catch_up_card_forgets_what_was_missed(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
        env.deliver(msg(msg_id=1))
        set_agent(ws, "live")
        hub = env.ingest.hub
        hub.now = lambda: datetime.now(UTC) + timedelta(days=1)  # type: ignore[method-assign]
        env.client.portal.call(hub.expire_once)  # pyright: ignore[reportOptionalMemberAccess]
    assert env.ingest._missed == {} and env.ingest._span == {}  # pyright: ignore[reportPrivateUsage]


def test_blocked_chat_is_not_read_on_catch_up(make_series: Callable[..., Series]) -> None:
    env = make_series(chat_blocklist=["7"])
    env.tg.history["7"] = [RecentMessage("Amal", "x", False, 1)]
    env.ingest._missed = {"7": 1}  # pyright: ignore[reportPrivateUsage]
    env.ingest._span = {"7": (1, 1)}  # pyright: ignore[reportPrivateUsage]
    with env.ws() as ws:
        ws.receive_json()
        env.client.portal.call(env.ingest.catch_up, True)  # pyright: ignore[reportOptionalMemberAccess]
    assert env.triaged == [] and env.rt.users == []


def test_look_at_photo_is_refused_while_paused(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.tg.photos[("7", 42)] = b"jpg"
    env.deliver(msg(msg_id=42, text="cap", photo=True))
    env.clock.t = 30
    env.close()
    (card,) = env.queue()
    assert card["has_photo"] is True
    with env.ws() as ws:
        ws.receive_json()
        set_agent(ws, "paused")
    r = env.client.post(
        f"/api/cards/{card['id']}/look?token={env.token}", json={"version": card["version"]}
    )
    assert r.status_code == 409 and env.tg.photo_calls == []


# ── a stale pending card (B) ────────────────────────────────────────────────
@pytest.mark.parametrize("who", ["triage", "agent"])
def test_whole_thought_needing_nothing_retires_the_old_card(
    make_series: Callable[..., Series], who: str
) -> None:
    env = make_series()
    seen: list[InboxInput] = []
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(msg_id=1, text="can you come at 5?"))
        env.clock.t = 25
        env.close()
        old = frames_until(ws, "card.new")[-1]["payload"]
        if who == "triage":
            env.verdict.append(False)
        else:

            async def nothing(inp: InboxInput, step: StepHook | None = None) -> Draft | None:
                seen.append(inp)
                return None

            env.ingest._agent.run = nothing  # type: ignore[method-assign, union-attr]  # pyright: ignore
        env.deliver(msg(msg_id=2, text="never mind"))
        env.clock.t = 60
        env.close()
        got = [f for f in frames_until(ws, "card.update")]
        assert [f["type"] for f in got] == ["card.update"]
        assert got[0]["payload"]["id"] == old["id"] and got[0]["payload"]["status"] == "skipped"
        assert quiet(ws) == []  # no card.failed, no error screen
    # the agent / triage saw the whole thought, old item first
    inp = env.triaged[-1]
    assert [i.text for i in inp.items] == ["can you come at 5?", "never mind"]
    if who == "agent":
        assert [i.text for i in seen[0].items] == ["can you come at 5?", "never mind"]
    assert env.queue() == [] and env.tg.sent == []


def test_thought_is_capped(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.deliver(msg(msg_id=1, text="t0"))
    env.clock.t = 25
    env.close()
    for k in range(1, THOUGHT_KEEP + 5):
        env.deliver(msg(msg_id=1 + k, text=f"t{k}"))
        env.clock.t += 25
        env.close()
    assert len(env.triaged[-1].items) == THOUGHT_KEEP
    assert env.triaged[-1].items[-1].text == f"t{THOUGHT_KEEP + 4}"


def test_lost_race_on_retire_sends_nothing(
    make_series: Callable[..., Series], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(msg_id=1, text="can you come at 5?"))
        env.clock.t = 25
        env.close()
        old = frames_until(ws, "card.new")[-1]["payload"]
        env.verdict.append(False)
        queue = env.ingest.hub.queue

        async def lost(*_: Any, **__: Any) -> DecideResult:  # somebody else ended it first
            return DecideResult("already", await queue.get(old["id"]))

        monkeypatch.setattr(queue, "decide", lost)
        env.deliver(msg(msg_id=2, text="never mind"))
        env.clock.t = 60
        env.close()
        assert quiet(ws) == []  # no card.update, no card.failed
