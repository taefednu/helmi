"""Series = one thought: buffer per chat, triage, Inbox agent, one card per chat (CP1 1.4-1.6).
Time is a fake clock and ``close_due`` is called by hand: nothing here sleeps."""

import asyncio
import base64
import logging
import time
from collections.abc import Callable, Generator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from nod.agent.inbox import InboxInput
from nod.agent.runtime import AgentError, Draft, Image, Limits, StepHook, Tool
from nod.agent.triage import TriageResult
from nod.app import create_app
from nod.chat_policy import ChatInfo
from nod.live import VOICE_LOST, LiveIngest
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_live import CANARY, Env, FakeStt, frames_until, msg

BODY = "the-secret-text-of-a-message"


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class FakeRuntime:
    def __init__(self) -> None:
        self.users: list[str] = []
        self.images: list[Sequence[Image]] = []
        self.fail = False
        self.reply = "yes, 5 pm"

    async def run(
        self, *, system: str, user: str, tools: Sequence[Tool], limits: Limits,
        on_step: StepHook | None = None, images: Sequence[Image] = (), agent: str = "",
    ) -> Draft | None:  # fmt: skip
        self.users.append(user)
        self.images.append(images)
        if self.fail:
            raise AgentError("timeout")
        if on_step:
            await on_step("drafting reply")
        propose = next(t for t in tools if t.name == "propose_reply")
        out = await propose.run({"text": self.reply})
        assert out.action is not None
        return Draft("Asks about the plan", "Reply: yes", [out.action])


class Series(Env):
    clock: Clock
    rt: FakeRuntime
    triaged: list[InboxInput]
    verdict: list[bool | Exception]
    ingest: LiveIngest

    def close(self) -> None:
        self.client.portal.call(self.ingest.close_due)  # pyright: ignore[reportOptionalMemberAccess]

    def typing(self, chat_id: str = "7") -> None:
        for h in self.tg.typing_handlers:
            self.client.portal.call(h, chat_id)  # pyright: ignore[reportOptionalMemberAccess]

    def status(self) -> dict[str, Any]:
        return self.client.get(f"/api/status?token={self.token}").json()


@pytest.fixture
def make_series(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[Callable[..., Series]]:
    stack: list[TestClient] = []
    monkeypatch.chdir(tmp_path)

    def make(
        stt: FakeStt | None = None, run_loop: bool = False, no_tg: bool = False,
        now: Callable[[], datetime] | None = None, **kw: Any,
    ) -> Series:  # fmt: skip
        kw.setdefault("db_path", ":memory:")
        s = Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            mode="live", expiry_check_seconds=3600,
            tg_send_delay_min_ms=0, tg_send_delay_max_ms=0, **kw,
        )  # fmt: skip
        tg = FakeTg(authorized=True)
        tg.infos = {
            "7": ChatInfo("private", 7, 7, ("sam",)),
            "8": ChatInfo("private", 8, 8, ("rustam",)),
        }
        clock, rt = Clock(), FakeRuntime()
        verdict: list[bool | Exception] = []
        triaged: list[InboxInput] = []

        async def triage_fn(inp: InboxInput) -> TriageResult:
            triaged.append(inp)
            v = verdict.pop(0) if verdict else True
            if isinstance(v, Exception):
                raise v
            return TriageResult(needs_action=v, reason="r", kind="question")

        app = create_app(
            s,
            now,
            ingest_factory=lambda hub: LiveIngest(hub, stt, rt, triage_fn, None, clock, run_loop),
            tg_client=None if no_tg else tg,
        )
        c = TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000))
        c.__enter__()
        stack.append(c)
        st = c.post("/api/pair/start").json()
        c.post("/api/pair/confirm", json={"code": st["code"]})
        pair = c.get(f"/api/pair/{st['pair_id']}").json()["token"]
        env = Series(c, tg, stt, pair)
        env.clock, env.rt, env.triaged, env.verdict = clock, rt, triaged, verdict
        env.ingest = app.state.hub.ingest
        return env

    yield make
    for c in stack:
        c.__exit__(None, None, None)


# tz: F2-1
def test_three_texts_make_one_card(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        for i, t in enumerate(("hi", "are you free", "tomorrow at 5?")):
            env.clock.t = i * 3
            env.deliver(msg(msg_id=10 + i, text=t))
        quiet = env.ingest.hub.settings.series_silence_seconds
        env.clock.t = 6 + quiet - 1
        env.close()
        assert env.queue() == []  # just short of the silence is not enough
        env.clock.t = 6 + quiet
        env.close()
        got = frames_until(ws, "card.new")
        kinds = [m["type"] for m in got]
        assert kinds == ["card.new"]  # no THINKING screen for incoming series
        card = got[-1]["payload"]
    assert [i.text for i in env.triaged[0].items] == ["hi", "are you free", "tomorrow at 5?"]
    assert len(env.queue()) == 1 and len(env.rt.users) == 1
    assert card["preview"] == "yes, 5 pm" and card["proposal"] == "Reply: yes"
    assert card["actions"] == [
        {"kind": "tg.send_message", "chat_id": "7", "chat_title": "Sam", "text": "yes, 5 pm",
         "reply_to": 12}
    ]  # fmt: skip


def test_typing_extends_the_wait_but_not_past_max(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.deliver(msg())
    for t in (20, 45, 70, 85):  # each within 25 s of the previous one
        env.clock.t = t
        env.typing()
        env.close()
        assert env.queue() == []
    env.clock.t = 89
    env.close()
    assert env.queue() == []
    env.clock.t = 90  # series_max_seconds from the first message
    env.close()
    assert len(env.queue()) == 1


# tz: F2-5
def test_voice_and_text_make_one_card(make_series: Callable[..., Series]) -> None:
    env = make_series(FakeStt("call me back"))

    async def audio() -> bytes:
        return b"ogg"

    env.deliver(msg(msg_id=1, text="", voice_seconds=65, voice_bytes=3, download_voice=audio))
    env.deliver(msg(msg_id=2, text="please"))
    env.clock.t = 30
    env.close()
    (inp,) = env.triaged
    assert [(i.kind, i.text, i.duration_seconds) for i in inp.items] == [
        ("voice", "call me back", 65),
        ("text", "please", None),
    ]
    assert len(env.queue()) == 1


# tz: F2-6, INV-9
def test_photo_is_a_caption_and_is_never_downloaded(make_series: Callable[..., Series]) -> None:
    env = make_series()

    async def boom() -> bytes:
        env.tg.media_downloads += 1
        raise AssertionError("a photo must not be downloaded")

    env.deliver(msg(text="look at this", photo=True, download_voice=boom))
    env.deliver(msg(msg_id=43, text="", photo=True, download_voice=boom))  # no caption
    env.deliver(msg(msg_id=44, text=""))  # sticker: no item
    env.clock.t = 25
    env.close()
    (inp,) = env.triaged
    assert [(i.kind, i.text) for i in inp.items] == [("photo", "look at this"), ("photo", "")]
    assert "[Photo] look at this" in env.rt.users[0]
    assert env.tg.media_downloads == 0
    assert len(env.queue()) == 1


def test_two_chats_make_two_cards(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.deliver(msg())
    env.deliver(
        msg(chat=ChatInfo("private", 8, 8, ("rustam",)), chat_title="Rustam", sender_name="Rustam")
    )
    assert env.status()["incoming"] == 2 and "incoming_from" not in env.status()
    env.clock.t = 25
    env.close()
    assert sorted(c["actions"][0]["chat_id"] for c in env.queue()) == ["7", "8"]
    assert env.status()["incoming"] == 0


def test_counter_names_the_one_writer(make_series: Callable[..., Series]) -> None:
    env = make_series()
    assert env.status()["incoming"] == 0
    env.deliver(msg())
    assert (env.status()["incoming"], env.status()["incoming_from"]) == (1, "Sam Karimov")
    env.clock.t = 25
    env.close()
    st = env.status()
    assert st["incoming"] == 0 and st["waiting"] == 1


# tz: F2-3
def test_message_after_the_card_makes_a_second_card_and_leaves_the_first(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(msg_id=1, text="first"))
        env.clock.t = 25
        env.close()
        old = frames_until(ws, "card.new")[-1]["payload"]
        env.rt.reply = "no, 6 pm"
        env.deliver(msg(msg_id=9, text="second"))
        env.clock.t = 60
        env.close()
        new = frames_until(ws, "card.new")[-1]["payload"]
        assert new["id"] != old["id"] and new["preview"] == "no, 6 pm"
        assert new["actions"][0]["reply_to"] == 9
    cards = {c["id"]: c for c in env.queue()}
    assert cards[old["id"]]["version"] == old["version"] == 1
    assert cards[old["id"]]["status"] == "pending" and cards[old["id"]]["preview"] == old["preview"]
    assert [i.text for i in env.triaged[-1].items] == ["second"]  # no merge into the old thought
    assert env.tg.sent == []


def test_approved_card_gets_a_new_card_not_an_update(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.deliver(msg(msg_id=1))
    env.clock.t = 25
    env.close()
    (card,) = env.queue()
    env.client.post(f"/api/cards/{card['id']}/approve?token={env.token}", json={"version": 1})
    env.deliver(msg(msg_id=2))
    env.clock.t = 60
    env.close()
    assert len(env.queue()) == 2


def test_triage_no_is_silent(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.verdict.append(False)
    env.deliver(msg(text="thanks"))
    env.clock.t = 25
    env.close()
    assert env.queue() == [] and env.rt.users == []


def test_triage_no_counts_hidden_bot_silent(make_series: Callable[..., Series]) -> None:
    env = make_series()
    assert env.status()["hidden_today"] == 0
    env.verdict.extend([False, False])
    env.deliver(msg(text="thanks"))
    env.clock.t = 25
    env.close()
    env.deliver(msg(msg_id=43, text="ok"))
    env.clock.t = 50
    env.close()
    assert env.status()["hidden_today"] == 2 and env.queue() == []
    assert env.tg.sent == []  # nothing goes out: F3-4


def test_hidden_count_resets_on_a_new_local_day(make_series: Callable[..., Series]) -> None:
    day = [datetime(2026, 11, 26, 10, tzinfo=UTC)]
    env = make_series(now=lambda: day[0])
    env.verdict.append(False)
    env.deliver(msg(text="thanks"))
    env.clock.t = 25
    env.close()
    assert env.status()["hidden_today"] == 1
    day[0] = datetime(2026, 11, 27, 10, tzinfo=UTC)
    assert env.status()["hidden_today"] == 0


def test_triage_failure_still_shows_a_card(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.verdict.append(AgentError("timeout"))
    env.deliver(msg())
    env.clock.t = 25
    env.close()
    assert len(env.queue()) == 1


def test_agent_error_fails_the_card_and_sends_nothing(
    make_series: Callable[..., Series], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    env = make_series()
    env.rt.fail = True
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg())
        env.clock.t = 25
        env.close()
        got = frames_until(ws, "card.failed")
        failed = got[-1]["payload"]
    assert failed["error"] == "Agent: timeout"
    assert [m["type"] for m in got] == ["card.thinking", "card.failed"]
    assert got[0]["payload"]["card_id"] == failed["card_id"]
    assert env.status()["incoming"] == 0
    assert env.queue() == [] and env.tg.sent == []
    assert BODY not in caplog.text and "Sam" not in caplog.text
    assert "series closed chat=7 items=1" in caplog.text


def test_failed_agent_on_a_new_series_fails_only_the_new_card(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(msg_id=1, text="first"))
        env.clock.t = 25
        env.close()
        old = frames_until(ws, "card.new")[-1]["payload"]
        env.rt.fail = True
        env.deliver(msg(msg_id=9, text="second"))
        env.clock.t = 60
        env.close()
        got = frames_until(ws, "card.failed")
        assert got[-1]["payload"]["card_id"] != old["id"]
    (kept,) = env.queue()
    assert kept["id"] == old["id"] and kept["status"] == "pending" and kept["version"] == 1
    assert env.tg.sent == []


def _split(env: Series, card: dict[str, Any], version: int | None = None) -> Any:
    return env.client.post(
        f"/api/cards/{card['id']}/split?token={env.token}",
        json={"version": card["version"] if version is None else version},
    )


def _series_card(env: Series, ws: Any, *texts: str) -> dict[str, Any]:
    for k, t in enumerate(texts, 1):
        env.deliver(msg(msg_id=k, text=t))
    env.clock.t += 25
    env.close()
    return frames_until(ws, "card.new")[-1]["payload"]


# tz: F2-4
def test_split_makes_a_card_per_message_and_sends_nothing(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = _series_card(env, ws, "one", "two", "three")
        assert card["parts"] == 3
        assert _split(env, card).status_code == 200
        env.clock.t += 25
        env.close()  # the three one-message series run as spawned tasks; let them finish
        hub = env.ingest.hub  # pyright: ignore[reportAttributeAccessIssue]

        async def drained() -> None:  # wait for the spawned series, not for a fixed time
            while hub._tasks:  # pyright: ignore[reportPrivateUsage]
                await asyncio.gather(*hub._tasks, return_exceptions=True)  # pyright: ignore[reportPrivateUsage]

        env.client.portal.call(drained)  # pyright: ignore[reportOptionalMemberAccess]
        frames = [f for f in frames_until(ws, "card.new")]
        assert frames[0]["type"] == "card.update" and frames[0]["payload"]["status"] == "skipped"
    cards = env.queue()
    assert len(cards) == 3 and all(c["parts"] == 1 for c in cards)
    assert sorted(i.items[0].text for i in env.triaged[1:]) == ["one", "three", "two"]
    assert all(len(i.items) == 1 for i in env.triaged[1:])
    assert sorted(c["actions"][0]["reply_to"] for c in cards) == [1, 2, 3]
    assert env.tg.sent == []


def test_split_part_that_triage_rejects_stays_silent(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = _series_card(env, ws, "one", "thanks")
        env.verdict.extend([True, False])
        assert _split(env, card).status_code == 200
        env.client.portal.call(asyncio.sleep, 0.05)  # pyright: ignore[reportOptionalMemberAccess]
    assert len(env.queue()) == 1


def test_split_stale_version_and_single_message_are_refused(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = _series_card(env, ws, "one", "two")
        assert _split(env, card, version=card["version"] + 1).status_code == 409
        assert env.queue()[0]["status"] == "pending"  # nothing changed
        single = _series_card(env, ws, "alone")
        assert single["parts"] == 1
        r = _split(env, single)
        assert r.status_code == 409 and r.json()["message"] == "Split unavailable"
    assert {c["status"] for c in env.queue()} == {"pending"} and env.tg.sent == []


def test_split_after_restart_is_unavailable(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = _series_card(env, ws, "one", "two")
        env.ingest._parts.clear()  # pyright: ignore[reportPrivateUsage]
        assert _split(env, card).status_code == 409
    assert env.queue()[0]["status"] == "pending"


def test_ws_split_decision(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = _series_card(env, ws, "one", "two")
        ws.send_json(
            {
                "type": "card.decide",
                "payload": {"card_id": card["id"], "decision": "split", "version": 1},
            }
        )
        got = frames_until(ws, "card.update")
        assert got[-1]["payload"]["status"] == "skipped"


def test_failed_agent_with_a_photo_does_not_remember_it(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(msg_id=1, text="first"))
        env.clock.t = 25
        env.close()
        frames_until(ws, "card.new")
        env.rt.fail = True
        env.tg.photos[("7", 42)] = PHOTO
        env.deliver(msg(msg_id=42, text=CAPTION, photo=True))
        env.clock.t = 60
        env.close()
        frames_until(ws, "card.failed")
    assert not env.ingest._photos  # pyright: ignore[reportPrivateUsage]


def quiet(ws: Any) -> list[str]:
    """Types of every frame the server sent so far (a ping is answered after them)."""
    ws.send_json({"type": "ping", "payload": {}})
    return [m["type"] for m in frames_until(ws, "pong")][:-1]


def test_agent_proposing_nothing_is_silent(make_series: Callable[..., Series]) -> None:
    env = make_series()

    async def nothing(
        inp: InboxInput, step: StepHook | None = None, *a: Any, **kw: Any
    ) -> Draft | None:
        return None

    env.ingest._agent.run = nothing  # type: ignore[method-assign, union-attr]  # pyright: ignore
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg())
        assert env.status()["incoming"] == 1
        env.clock.t = 25
        env.close()
        assert quiet(ws) == []
    assert env.queue() == [] and env.tg.sent == [] and env.status()["incoming"] == 0


def test_inbox_work_does_not_open_the_thinking_screen(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg())
        env.clock.t = 25
        env.close()
        assert quiet(ws) == ["card.new"]
    assert env.status()["incoming"] == 0


def test_inject_goes_through_the_series(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.client.portal.call(env.ingest.inject, "7", "hey", None)  # type: ignore[union-attr]  # the HTTP door is closed in live (T14)
    assert env.queue() == []
    env.clock.t = 25
    env.close()
    assert len(env.queue()) == 1


def test_typing_is_subscribed_once(make_series: Callable[..., Series]) -> None:
    env = make_series()
    assert len(env.tg.typing_handlers) == 1 and len(env.tg.handlers) == 1


def test_background_loop_closes_a_series_by_itself(make_series: Callable[..., Series]) -> None:
    env = make_series(run_loop=True, series_silence_seconds=0.1)
    env.clock.t = 0
    env.deliver(msg())
    env.clock.t = 1  # past the silence: the loop wakes on its own timeout
    for _ in range(100):
        if env.queue():
            break
        time.sleep(0.05)
    assert len(env.queue()) == 1


def test_voice_that_fails_stt_still_reaches_the_agent(make_series: Callable[..., Series]) -> None:
    env = make_series(FakeStt(fail=True))
    env.deliver(msg(msg_id=1, text="", voice_seconds=5))
    env.clock.t = 25
    env.close()
    (inp,) = env.triaged
    assert [(i.kind, i.text) for i in inp.items] == [("voice", VOICE_LOST)]
    assert VOICE_LOST in env.rt.users[0] and len(env.queue()) == 1


def test_voice_over_the_limit_is_not_downloaded_but_reaches_the_agent(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(FakeStt(), voice_max_seconds=60)
    downloaded: list[int] = []

    async def audio() -> bytes:
        downloaded.append(1)
        return b"ogg"

    env.deliver(msg(msg_id=1, text="", voice_seconds=61, download_voice=audio))
    env.deliver(msg(msg_id=2, text="call me"))
    env.clock.t = 25
    env.close()
    (inp,) = env.triaged
    assert [i.text for i in inp.items] == [VOICE_LOST, "call me"]
    assert downloaded == [] and env.stt is not None and env.stt.calls == []


def test_voice_download_that_hangs_times_out(make_series: Callable[..., Series]) -> None:
    env = make_series(FakeStt(), download_timeout_seconds=0.05)

    async def hang() -> bytes:
        await asyncio.Event().wait()
        return b""

    env.deliver(msg(msg_id=1, text="", voice_seconds=5, download_voice=hang))
    env.clock.t = 25
    env.close()
    (inp,) = env.triaged
    assert [i.text for i in inp.items] == [VOICE_LOST]


def test_group_series_names_every_sender(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.tg.infos["7"] = ChatInfo("private", 7, 7, ("sam",))
    env.deliver(msg(msg_id=1, text="one", sender_name="Sam Karimov"))
    env.deliver(msg(msg_id=2, text="two", sender_name="Rustam"))
    st = env.status()
    assert (st["incoming"], st["incoming_from"]) == (1, "Rustam")
    env.clock.t = 25
    env.close()
    (inp,) = env.triaged
    assert [i.sender for i in inp.items] == ["Sam Karimov", "Rustam"]
    assert 'sender="Sam Karimov" type="text">one' in env.rt.users[0]
    assert 'sender="Rustam" type="text">two' in env.rt.users[0]


def test_inject_without_telegram_still_closes_the_series(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(run_loop=True, no_tg=True, series_silence_seconds=0.1)
    env.client.portal.call(env.ingest.inject, "7", "hey", None)  # type: ignore[union-attr]  # T14
    assert env.status()["incoming"] == 1
    env.clock.t = 1
    for _ in range(100):
        if env.status()["incoming"] == 0:
            break
        time.sleep(0.05)
    assert env.status()["incoming"] == 0


def test_shutdown_cancels_the_loop(make_series: Callable[..., Series]) -> None:
    env = make_series(run_loop=True)
    env.deliver(msg())
    task = env.ingest._loop_task  # pyright: ignore[reportPrivateUsage]
    assert task is not None and not task.done()
    env.client.__exit__(None, None, None)
    assert task.done()


# ── CP1 1.6: "Look at photo" ──────────────────────────────────────────────────
PHOTO = b"\xff\xd8\xff\xe0JPEG-MARKER-9f3a" + bytes(range(40))
CAPTION = "what do you think of this"


def photo_series(env: Series, ws: Any) -> dict[str, Any]:
    """A series with a photo; returns its pending card."""
    env.tg.photos[("7", 42)] = PHOTO
    env.deliver(msg(msg_id=42, text=CAPTION, photo=True))
    env.clock.t = 25
    env.close()
    return frames_until(ws, "card.new")[-1]["payload"]


def look(ws: Any, card: dict[str, Any], version: int | None = None) -> None:
    ws.send_json(
        {
            "type": "card.look",
            "payload": {"card_id": card["id"], "version": version or card["version"]},
        }
    )


# tz: F2-6, INV-9
def test_no_action_no_download_but_the_card_offers_it(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
    assert card["has_photo"] is True
    assert env.tg.photo_calls == [] and env.tg.media_downloads == 0
    assert env.rt.images == [()]  # the series run saw no image


def test_flag_only_while_pending(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        look(ws, card)
        thinking = frames_until(ws, "card.update")[-1]["payload"]
    assert thinking["status"] == "thinking" and "has_photo" not in thinking


def test_look_after_the_card_changed_is_refused(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        ok = env.client.portal.call(  # pyright: ignore[reportOptionalMemberAccess]
            env.ingest.look,
            card["id"],
            card["version"] + 1,  # the card moved on meanwhile
        )
    assert ok is False and env.tg.photo_calls == []
    (now,) = env.queue()
    assert now["status"] == "pending"


def test_photo_download_that_hangs_puts_the_card_back(make_series: Callable[..., Series]) -> None:
    env = make_series(download_timeout_seconds=0.05)
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        env.tg.photo_hangs = True
        look(ws, card)
        got = frames_until(ws, "error")
        assert got[-1]["payload"]["message"] == "Photo unavailable"
        (now,) = env.queue()
        assert now["status"] == "pending"
        env.tg.photo_hangs = False  # the chat lock was released: the next look goes through
        look(ws, card, version=now["version"])
        frames_until(ws, "card.update")
        assert frames_until(ws, "card.update")[-1]["payload"]["status"] == "pending"


def test_text_only_card_has_no_flag(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg(text="hello"))
        env.clock.t = 25
        env.close()
        card = frames_until(ws, "card.new")[-1]["payload"]
    assert "has_photo" not in card


# tz: F2-6, INV-9
def test_look_downloads_once_and_redraws(make_series: Callable[..., Series]) -> None:
    env = make_series(photo_max_bytes=1000)
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        env.rt.reply = "nice photo, love the light"
        look(ws, card)
        thinking = frames_until(ws, "card.update")[-1]["payload"]
        done = frames_until(ws, "card.update")[-1]["payload"]
    assert (thinking["status"], thinking["version"]) == ("thinking", card["version"] + 1)
    assert done["status"] == "pending" and done["version"] == card["version"] + 2
    assert done["preview"] == "nice photo, love the light" and done["has_photo"] is True
    assert env.tg.photo_calls == [("7", 42, 1000)]  # exactly one download, with the limit
    (images,) = env.rt.images[1:]
    assert [(i.media_type, i.data) for i in images] == [("image/jpeg", PHOTO)]
    assert len(env.rt.users) == 2 and "[Photo] " + CAPTION in env.rt.users[1]


def test_bytes_stay_out_of_logs_and_db(
    make_series: Callable[..., Series], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        look(ws, card)
        frames_until(ws, "card.update")
        frames_until(ws, "card.update")

    async def dump() -> str:
        lines = [line async for line in env.ingest.hub.db._conn.iterdump()]  # pyright: ignore
        return "\n".join(lines)

    db = env.client.portal.call(dump)  # pyright: ignore[reportOptionalMemberAccess]
    seen = db + caplog.text + str(env.queue())
    assert b"JPEG-MARKER" not in seen.encode()
    assert "JPEG-MARKER" not in seen and base64.b64encode(PHOTO).decode() not in seen
    assert CAPTION not in caplog.text


def test_stale_version_is_rejected(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        look(ws, card, version=card["version"] + 5)
        got = frames_until(ws, "card.update")
    assert [m["type"] for m in got] == ["error", "card.update"]
    assert got[0]["payload"]["code"] == "stale_card"
    assert got[1]["payload"]["version"] == card["version"]
    assert env.tg.photo_calls == []


def test_unavailable_after_restart_keeps_the_card(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        env.ingest._photos.clear()  # pyright: ignore[reportPrivateUsage]  # what a restart does
        look(ws, card)
        err = frames_until(ws, "error")[-1]["payload"]
    assert err["message"] == "Photo unavailable"
    (now,) = env.queue()
    assert (now["status"], now["version"]) == ("pending", card["version"])
    assert "has_photo" not in now and env.tg.photo_calls == []


@pytest.mark.parametrize("why", ["gone", "too_big"])
def test_download_failure_puts_the_card_back(make_series: Callable[..., Series], why: str) -> None:
    env = make_series(photo_max_bytes=10 if why == "too_big" else 1000)
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        if why == "gone":
            env.tg.photos.clear()
        look(ws, card)
        got = frames_until(ws, "error")
    assert [m["type"] for m in got] == ["card.update", "card.update", "error"]
    assert got[-1]["payload"]["message"] == "Photo unavailable"
    (now,) = env.queue()
    assert now["status"] == "pending" and now["preview"] == card["preview"]
    assert env.rt.images == [()]  # the model was never called with an image


def test_agent_failure_puts_the_card_back(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        env.rt.fail = True
        look(ws, card)
        got = frames_until(ws, "error")
    assert got[-1]["payload"]["code"] == "internal"
    (now,) = env.queue()
    assert now["status"] == "pending" and now["preview"] == card["preview"]
    assert env.tg.media_downloads == 1


def test_rest_look(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        url = f"/api/cards/{card['id']}/look?token={env.token}"
        stale = env.client.post(url, json={"version": card["version"] + 1})
        assert stale.status_code == 409 and stale.json()["version"] == card["version"]
        assert env.client.post(url, json={"version": card["version"]}).status_code == 202
        frames_until(ws, "card.update")
        frames_until(ws, "card.update")
    gone = env.client.post(f"/api/cards/nope/look?token={env.token}", json={"version": 1})
    assert gone.status_code == 404 and env.tg.photo_calls == [("7", 42, 3 * 1024 * 1024)]


def test_inv8_long_reply_is_on_the_card_and_in_telegram_byte_for_byte(
    make_series: Callable[..., Series],
) -> None:
    """INV-8 (spec-v2 §0.3): the text on the glasses is the text that leaves, never cut."""
    text = "Привет! Да, в пять подойдёт 🙌👨\u200d👩\u200d👧 " * 20
    text = text.strip() + " o\u02bbzbek\n\nконец"  # noqa: RUF001
    assert len(text) > 600
    env = make_series()
    env.rt.reply = text
    env.deliver(msg(msg_id=5))
    env.clock.t = 25
    env.close()
    (card,) = env.queue()
    assert card["preview"].encode() == text.encode()
    r = env.client.post(f"/api/cards/{card['id']}/approve?token={env.token}", json={"version": 1})
    assert r.status_code == 202
    for _ in range(200):
        if env.tg.sent:
            break
        time.sleep(0.05)
    assert [t.encode() for _, t, _ in env.tg.sent] == [text.encode()]


# INV-6 / F27-2: a message of a forbidden chat reaches the first handler (as a live Telegram
# update does; the dev door is closed in live, T14) and leaves no trace in the model calls, DB, logs
def test_forbidden_chat_canary_leaves_no_trace(
    make_series: Callable[..., Series], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env = make_series(db_path=str(tmp_path / "nod.db"), chat_blocklist=["rustam"])
    permits = env.ingest.hub.rules.permits
    seen: list[int] = []

    async def spy(chat: ChatInfo, archived: Any) -> bool:
        seen.append(chat.marked_id)
        return await permits(chat, archived)

    env.ingest.hub.rules.permits = spy  # type: ignore[method-assign]
    count = env.ingest.hub.rules.count
    counted: list[str] = []

    async def count_spy(chat_id: str, *a: Any) -> None:
        counted.append(chat_id)
        await count(chat_id, *a)

    env.ingest.hub.rules.count = count_spy  # type: ignore[method-assign]
    allowed, no = f"allowed {CANARY}", f"forbidden {CANARY}"
    env.deliver(msg(msg_id=1, text=allowed))  # chat 7: the positive pair
    env.deliver(msg(msg_id=2, text=no, chat=ChatInfo("private", 8, 8, ("rustam",))))  # blocklist
    env.deliver(msg(msg_id=3, text=no, chat=ChatInfo("group", 9, -9, ("team",))))  # not allowlisted
    env.deliver(msg(msg_id=4, text=no, chat=ChatInfo("bot", 10, 10)))
    assert seen == [7, 8, -9, 10]  # every update reached the cutoff: the test is not vacuous
    assert counted == ["7"]  # the cutoff is the FIRST line: a forbidden chat is not even counted
    env.clock.t = 10_000
    env.close()
    assert len(env.rt.users) == 1 and allowed in env.rt.users[0]  # the allowed marker IS seen
    assert all(no not in u for u in env.rt.users)
    assert all(no not in i.text for inp in env.triaged for i in inp.items)
    assert len(env.queue()) == 1 and no not in str(env.queue())
    assert no not in caplog.text
    for f in tmp_path.rglob("*"):
        assert not f.is_file() or no.encode() not in f.read_bytes(), f.name
