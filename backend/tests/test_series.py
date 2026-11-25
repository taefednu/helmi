"""Series = one thought: buffer per chat, triage, Inbox agent, one card per chat (CP1 1.4-1.6).
Time is a fake clock and ``close_due`` is called by hand: nothing here sleeps."""

import logging
import time
from collections.abc import Callable, Generator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from nod.agent.inbox import InboxInput
from nod.agent.runtime import AgentError, Draft, Limits, StepHook, Tool
from nod.agent.triage import TriageResult
from nod.app import create_app
from nod.chat_policy import ChatInfo
from nod.live import LiveIngest
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_live import Env, FakeStt, frames_until, msg

BODY = "the-secret-text-of-a-message"


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class FakeRuntime:
    def __init__(self) -> None:
        self.users: list[str] = []
        self.fail = False
        self.reply = "yes, 5 pm"

    async def run(
        self, *, system: str, user: str, tools: Sequence[Tool], limits: Limits,
        on_step: StepHook | None = None,
    ) -> Draft | None:  # fmt: skip
        self.users.append(user)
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

    def make(stt: FakeStt | None = None, run_loop: bool = False, **kw: Any) -> Series:
        s = Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            mode="live", db_path=":memory:", expiry_check_seconds=3600,
            tg_send_delay_min_ms=0, tg_send_delay_max_ms=0, **kw,
        )  # fmt: skip
        tg = FakeTg(authorized=True)
        tg.infos = {
            "7": ChatInfo("private", 7, 7, ("amal",)),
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
            ingest_factory=lambda hub: LiveIngest(hub, stt, rt, triage_fn, clock, run_loop),
            tg_client=tg,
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


def test_three_texts_make_one_card(make_series: Callable[..., Series]) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        for i, t in enumerate(("hi", "are you free", "tomorrow at 5?")):
            env.clock.t = i * 3
            env.deliver(msg(msg_id=10 + i, text=t))
        env.clock.t = 6 + 24
        env.close()
        assert env.queue() == []  # 24 s of quiet is not enough
        env.clock.t = 6 + 25
        env.close()
        got = frames_until(ws, "card.new")
        kinds = [m["type"] for m in got]
        assert kinds == ["card.new"]  # no THINKING screen for incoming series
        card = got[-1]["payload"]
    assert [i.text for i in env.triaged[0].items] == ["hi", "are you free", "tomorrow at 5?"]
    assert len(env.queue()) == 1 and len(env.rt.users) == 1
    assert card["preview"] == "yes, 5 pm" and card["proposal"] == "Reply: yes"
    assert card["actions"] == [
        {"kind": "tg.send_message", "chat_id": "7", "chat_title": "Amal", "text": "yes, 5 pm",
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
    assert (env.status()["incoming"], env.status()["incoming_from"]) == (1, "Amal Karimov")
    env.clock.t = 25
    env.close()
    st = env.status()
    assert st["incoming"] == 0 and st["waiting"] == 1


def test_new_series_updates_the_pending_card_and_old_tap_is_stale(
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
        upd = frames_until(ws, "card.update")[-1]["payload"]
        assert (upd["id"], upd["version"], upd["preview"]) == (old["id"], 2, "no, 6 pm")
        assert upd["actions"][0]["reply_to"] == 9
        r = env.client.post(
            f"/api/cards/{old['id']}/approve?token={env.token}", json={"version": old["version"]}
        )
        assert r.status_code == 409
    assert len(env.queue()) == 1 and env.tg.sent == []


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
    assert BODY not in caplog.text and "Amal" not in caplog.text
    assert "series closed chat=7 items=1" in caplog.text


def quiet(ws: Any) -> list[str]:
    """Types of every frame the server sent so far (a ping is answered after them)."""
    ws.send_json({"type": "ping", "payload": {}})
    return [m["type"] for m in frames_until(ws, "pong")][:-1]


def test_agent_proposing_nothing_is_silent(make_series: Callable[..., Series]) -> None:
    env = make_series()

    async def nothing(inp: InboxInput, step: StepHook | None = None) -> Draft | None:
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
    r = env.client.post(f"/api/dev/inject?token={env.token}", json={"chat": "7", "text": "hey"})
    assert r.status_code == 202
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
