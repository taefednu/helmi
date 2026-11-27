import logging
import signal
from collections.abc import Callable, Collection, Generator
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from nod.adapters.tg_client import IncomingMessage
from nod.app import create_app
from nod.chat_policy import ChatInfo
from nod.gateway import Hub
from nod.live import LiveIngest
from nod.schemas import Action, TgSendMessage
from nod.settings import Settings
from nod.stt import SttError
from tests.fake_tg import FakeTg

SECRET = "the-secret-text-of-a-message"
VOICE_TEXT = "a transcript nobody may log"
OGG = b"OggS-fake-audio"
CANARY = "CANARY-7f3a"


class FakeStt:
    def __init__(self, text: str = VOICE_TEXT, fail: bool = False) -> None:
        self.text, self.fail = text, fail
        self.calls: list[tuple[int, str]] = []
        self.langs: list[frozenset[str]] = []

    async def transcribe(self, audio: bytes, filename: str, langs: Collection[str] = ()) -> str:
        self.calls.append((len(audio), filename))
        self.langs.append(frozenset(langs))
        if self.fail:
            raise SttError("provider down")
        return self.text


LOUD = b"\x00\x20" * 320  # s16 samples of 8192: well above the silence threshold


async def _no() -> bool:
    return False


async def _audio() -> bytes:
    return OGG


def msg(**kw: Any) -> IncomingMessage:
    base = IncomingMessage(
        chat=ChatInfo("private", 7, 7, ("amal",)), chat_title="Amal", sender_name="Amal Karimov",
        msg_id=42, text=SECRET, voice_seconds=None, service=False, is_archived=_no,
        download_voice=_audio, voice_bytes=len(OGG),
    )  # fmt: skip
    return replace(base, **kw)


class Env:
    def __init__(self, client: TestClient, tg: FakeTg, stt: FakeStt | None, token: str) -> None:
        self.client, self.tg, self.stt, self.token = client, tg, stt, token

    def deliver(self, m: IncomingMessage) -> None:
        assert self.tg.handlers
        for h in self.tg.handlers:  # every registered handler sees the update, as in Telethon
            self.client.portal.call(h, m)  # pyright: ignore[reportOptionalMemberAccess]

    def seed_card(self, chat_id: str = "7", title: str = "Amal") -> None:
        """A pending card with a send action (the live path makes it only with the AI engine)."""
        ingest = cast("LiveIngest", cast("FastAPI", self.client.app).state.hub.ingest)
        send = TgSendMessage(
            kind="tg.send_message", chat_id=chat_id, chat_title=title, text="ok", reply_to=42
        )
        actions: list[Action] = [send]
        assert self.client.portal is not None
        self.client.portal.call(
            ingest._card,  # pyright: ignore[reportPrivateUsage]
            "incoming",
            "Amal Karimov",
            "gist",
            "Reply: ok?",
            "ok",
            actions,
        )

    def ws(self) -> Any:
        return self.client.websocket_connect(f"/ws?token={self.token}")

    def queue(self) -> list[dict[str, Any]]:
        return self.client.get(f"/api/queue?token={self.token}").json()


def frames_until(ws: WebSocketTestSession, last: str, seconds: int = 10) -> list[dict[str, Any]]:
    """Frames up to ``last`` (status frames skipped). A frame that never comes fails the test
    after ``seconds`` instead of hanging it (SIGALRM interrupts the blocking receive)."""

    def late(*_: Any) -> None:
        raise TimeoutError(f"no {last!r} frame in {seconds} s")

    old = signal.signal(signal.SIGALRM, late)
    signal.alarm(seconds)
    try:
        out: list[dict[str, Any]] = []
        while not out or out[-1]["type"] != last:
            m = ws.receive_json()
            if m["type"] != "status" and (m["type"] != "agents" or last == "agents"):
                out.append(m)  # tile pushes are noise unless asked for
        return out
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


@pytest.fixture
def make_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[Callable[..., Env]]:
    stack: list[TestClient] = []
    monkeypatch.chdir(tmp_path)  # a stray file written by the code under test would show up here

    def make(stt: FakeStt | None = None, authorized: bool = True, **kw: Any) -> Env:
        kw.setdefault("db_path", ":memory:")
        s = Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            mode="live", expiry_check_seconds=3600,
            tg_send_delay_min_ms=0, tg_send_delay_max_ms=0, **kw,
        )  # fmt: skip
        tg = FakeTg(authorized=authorized)
        tg.infos = {"7": ChatInfo("private", 7, 7, ("amal",))}
        app = create_app(s, ingest_factory=lambda hub: LiveIngest(hub, stt), tg_client=tg)
        c = TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000))
        c.__enter__()
        stack.append(c)
        st = c.post("/api/pair/start").json()
        c.post("/api/pair/confirm", json={"code": st["code"]})
        token = c.get(f"/api/pair/{st['pair_id']}").json()["token"]
        return Env(c, tg, stt, token)

    yield make
    for c in stack:
        c.__exit__(None, None, None)


def test_card_approve_sends(make_env: Callable[..., Env]) -> None:
    env = make_env()
    with env.ws() as ws:
        ws.receive_json()  # hello
        env.seed_card()
        got = frames_until(ws, "card.new")
        assert [m["type"] for m in got] == ["card.thinking", "card.new"]
        card = got[1]["payload"]
        assert card["actions"] == [
            {"kind": "tg.send_message", "chat_id": "7", "chat_title": "Amal", "text": "ok",
             "reply_to": 42}
        ]  # fmt: skip
        r = env.client.post(
            f"/api/cards/{card['id']}/approve?token={env.token}", json={"version": 1}
        )
        assert r.status_code == 202
        assert frames_until(ws, "card.done")[-1]["payload"]["card_id"] == card["id"]
    assert env.tg.sent == [("7", "ok", 42)]


# INV-5: without an AI engine a message makes no card, so its text reaches neither DB nor logs
def test_no_engine_no_card_and_ai_is_down(
    make_env: Callable[..., Env], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env = make_env(FakeStt(f"voice {CANARY}"), db_path=str(tmp_path / "nod.db"))
    env.deliver(msg(text=f"text {CANARY}"))
    env.deliver(msg(msg_id=43, text="", voice_seconds=3))
    env.client.post(f"/api/dev/inject?token={env.token}", json={"chat": "amal", "text": CANARY})
    assert env.queue() == []
    assert env.client.get(f"/api/status?token={env.token}").json()["integrations"]["ai"] == "down"
    assert CANARY not in caplog.text
    for f in tmp_path.rglob("*"):
        assert not f.is_file() or CANARY.encode() not in f.read_bytes(), f.name


@pytest.mark.parametrize(
    "m",
    [
        msg(chat=ChatInfo("group", 8, -8, ("team",))),  # group outside the allowlist
        msg(chat=ChatInfo("bot", 9, 9)),
        msg(chat=ChatInfo("channel", 9, -1009)),
        msg(chat=ChatInfo("private", 1, 1, is_self=True)),
        msg(is_archived=lambda: _yes()),
        msg(service=True),
    ],
    ids=["group", "bot", "channel", "saved", "archived", "service"],
)
# tz: INV-6
def test_forbidden_chats_make_no_card(make_env: Callable[..., Env], m: IncomingMessage) -> None:
    env = make_env(FakeStt())
    env.deliver(m)
    assert env.queue() == []


async def _yes() -> bool:
    return True


# tz: INV-6
def test_blocklisted_private_chat_makes_no_card(make_env: Callable[..., Env]) -> None:
    env = make_env(chat_blocklist=["amal"])
    env.deliver(msg())
    assert env.queue() == []


def test_voice_that_cannot_be_transcribed_makes_no_card(
    make_env: Callable[..., Env], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    voice = msg(text="", voice_seconds=3)
    for stt in (None, FakeStt(fail=True)):
        env = make_env(stt)
        env.deliver(voice)
        assert env.queue() == []
    assert "provider down" not in caplog.text


def test_no_message_text_in_logs(
    make_env: Callable[..., Env], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)  # aiosqlite DEBUG echoes SQL parameters
    env = make_env(FakeStt())
    with env.ws() as ws:
        ws.receive_json()
        env.deliver(msg())
        env.deliver(msg(text="", voice_seconds=3))
        env.seed_card()
        frames_until(ws, "card.new")
    env.deliver(msg(text="", voice_seconds=3, download_voice=_boom))  # error path
    assert SECRET not in caplog.text and VOICE_TEXT not in caplog.text
    assert "Amal" not in caplog.text


async def _boom() -> bytes:
    raise RuntimeError(f"cannot fetch {SECRET}")


def test_glasses_voice_command_and_edit(make_env: Callable[..., Env]) -> None:
    stt = FakeStt("call Amal tomorrow")
    env = make_env(stt)
    with env.ws() as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start", "payload": {"purpose": "command", "sample_rate": 16000}}
        )
        ws.send_bytes(LOUD)
        ws.send_json({"type": "audio.end", "payload": {}})
        card = frames_until(ws, "card.new")[-1]["payload"]
        assert card["source"] == "command" and card["actions"] == []
        assert (card["gist"], card["proposal"]) == ("You asked: call Amal tomorrow", "Noted")
        assert stt.calls[0][1] == "voice.wav" and stt.calls[0][0] > 640  # WAV header added

        env.seed_card()  # a card with a send action to edit
        frames_until(ws, "card.new")
        target = env.queue()[-1]
        stt.text = "sure, 5 pm works"
        ws.send_json(
            {
                "type": "audio.start",
                "payload": {"purpose": "edit", "card_id": target["id"], "sample_rate": 16000},
            }
        )
        ws.send_bytes(LOUD)
        ws.send_json({"type": "audio.end", "payload": {}})
        frames_until(ws, "card.update")  # thinking
        new = frames_until(ws, "card.update")[-1]["payload"]
    assert new["status"] == "pending" and new["preview"] == "sure, 5 pm works"
    assert new["actions"][0]["text"] == "sure, 5 pm works"  # what is sent is what was shown


def test_silent_audio_skips_stt_and_makes_no_card(make_env: Callable[..., Env]) -> None:
    stt = FakeStt("そのようにしました。")
    env = make_env(stt)
    with env.ws() as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start", "payload": {"purpose": "command", "sample_rate": 16000}}
        )
        ws.send_bytes(b"\0" * 121_644)
        ws.send_json({"type": "audio.end", "payload": {}})
        err = frames_until(ws, "error")[-1]["payload"]
    assert (err["code"], err["message"]) == ("bad_request", "no_speech")
    assert stt.calls == [] and env.queue() == []


def test_voice_failure_reports_error_and_restores_the_edited_card(
    make_env: Callable[..., Env],
) -> None:
    env = make_env(FakeStt(fail=True))
    with env.ws() as ws:
        ws.receive_json()
        env.seed_card()
        card = frames_until(ws, "card.new")[-1]["payload"]
        ws.send_json(
            {
                "type": "audio.start",
                "payload": {"purpose": "edit", "card_id": card["id"], "sample_rate": 16000},
            }
        )
        ws.send_json({"type": "audio.end", "payload": {}})
        got: list[dict[str, Any]] = []
        while not any(m["type"] == "error" for m in got):
            got.append(ws.receive_json())
    assert env.queue()[0]["status"] == "pending" and env.queue()[0]["preview"] == "ok"


def test_inject_in_live_without_engine_makes_no_card(make_env: Callable[..., Env]) -> None:
    env = make_env(authorized=False)  # no Telegram needed
    r = env.client.post(
        f"/api/dev/inject?token={env.token}", json={"chat": "amal", "text": "hello there"}
    )
    assert r.status_code == 202 and env.queue() == []


def test_status_reports_real_integrations(make_env: Callable[..., Env]) -> None:
    def integ(env: Env) -> dict[str, str]:
        return env.client.get(f"/api/status?token={env.token}").json()["integrations"]

    # no Google token yet (calendar arrives in phase 4): calendar is down, not a fake ok
    assert integ(make_env(FakeStt())) == {
        "telegram": "ok", "calendar": "down", "stt": "ok", "ai": "down",
    }  # fmt: skip
    assert integ(make_env(None, authorized=False)) == {
        "telegram": "down", "calendar": "down", "stt": "down", "ai": "down",
    }  # fmt: skip


def test_calendar_ok_once_the_google_token_exists(
    make_env: Callable[..., Env], tmp_path: Path
) -> None:
    token = tmp_path / "google_token.json"
    token.write_text("{}")
    env = make_env(FakeStt(), google_token_path=token)
    st = env.client.get(f"/api/status?token={env.token}").json()
    assert st["integrations"]["calendar"] == "ok"


def test_messages_flow_after_sign_in_without_restart(make_env: Callable[..., Env]) -> None:
    env = make_env(FakeStt(), authorized=False)
    assert env.tg.handler is None  # not receiving before sign-in
    assert env.client.post("/api/telegram/login").status_code == 202
    env.tg.outcomes.put_nowait("ok")
    for _ in range(50):  # the QR task runs on the app loop
        if env.tg.handler is not None:
            break
        env.client.get("/api/telegram/status")
    assert env.tg.handler is not None
    st = env.client.get(f"/api/status?token={env.token}").json()
    assert st["integrations"]["telegram"] == "ok"


def test_phone_code_sign_in_over_http_with_2fa(make_env: Callable[..., Env]) -> None:
    env = make_env(FakeStt(), authorized=False)
    env.tg.needs_2fa = True
    post = env.client.post
    r = post("/api/telegram/phone", json={"phone": "bad"})
    assert (r.status_code, r.json()["message"]) == (400, "bad_phone")
    assert post("/api/telegram/phone", json={"phone": env.tg.phone}).status_code == 204
    r = post("/api/telegram/code", json={"phone": env.tg.phone, "code": "0"})
    assert (r.status_code, r.json()["message"]) == (400, "wrong_code")
    ok = post("/api/telegram/code", json={"phone": env.tg.phone, "code": env.tg.code})
    assert ok.status_code == 204
    assert env.client.get("/api/telegram/status").json()["state"] == "password"
    assert post("/api/telegram/password", json={"password": "right"}).status_code == 204
    assert env.client.get("/api/telegram/status").json()["state"] == "connected"
    assert env.tg.handler is not None  # receiving now, no restart


def test_phone_endpoints_are_local_only(make_env: Callable[..., Env]) -> None:
    env = make_env()
    remote = TestClient(env.client.app, client=("192.168.1.50", 50000))
    assert remote.post("/api/telegram/phone", json={"phone": "1"}).status_code == 403
    assert remote.post("/api/telegram/code", json={"phone": "1", "code": "1"}).status_code == 403


def test_glasses_command_without_stt_reports_error_and_no_card(
    make_env: Callable[..., Env],
) -> None:
    env = make_env(None)
    with env.ws() as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "audio.start", "payload": {"purpose": "command", "sample_rate": 16000}}
        )
        ws.send_bytes(b"\0" * 640)
        ws.send_json({"type": "audio.end", "payload": {}})
        assert frames_until(ws, "error")[-1]["payload"]["code"] == "internal"
    assert env.queue() == []


def test_thinking_card_always_ends(make_env: Callable[..., Env]) -> None:
    env = make_env()

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("db down")

    with env.ws() as ws:
        ws.receive_json()
        hub: Hub = cast(FastAPI, env.client.app).state.hub
        hub.queue.create = broken  # pyright: ignore[reportAttributeAccessIssue]
        env.seed_card()
        got = frames_until(ws, "card.failed")
    assert [m["type"] for m in got] == ["card.thinking", "card.failed"]


def poll(env: Env, want: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    for _ in range(100):  # the QR task runs on the app loop
        st: dict[str, Any] = env.client.get("/api/telegram/status").json()
        if want(st):
            return st
    raise AssertionError("state never reached")


def test_telegram_page_is_local_only(make_env: Callable[..., Env]) -> None:
    env = make_env(authorized=False)
    assert env.client.get("/telegram").status_code == 200
    remote = TestClient(env.client.app, client=("192.168.1.50", 50000))
    assert remote.get("/telegram").status_code == 403
    assert remote.get("/api/telegram/status").status_code == 403
    assert remote.post("/api/telegram/login").status_code == 403
    assert remote.post("/api/telegram/password", json={"password": "x"}).status_code == 403
    rebound = {"host": "evil.example"}
    assert env.client.get("/telegram", headers=rebound).status_code == 403


def test_telegram_not_configured_without_keys() -> None:
    s = Settings(_env_file=None, mode="live", db_path=":memory:")  # pyright: ignore[reportCallIssue]
    with TestClient(create_app(s), client=("127.0.0.1", 1), base_url="http://localhost") as c:
        assert c.get("/telegram").status_code == 200
        assert c.get("/api/telegram/status").json() == {
            "state": "not_configured",
            "qr_svg": None,
            "qr_refresh_in": None,
        }
        assert c.post("/api/telegram/login").status_code == 202  # harmless
        assert c.get("/api/health").json()["ok"] is True


def test_qr_sign_in_with_expiry_and_2fa(
    make_env: Callable[..., Env], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    env = make_env(authorized=False)
    env.tg.password = "pw-123-secret"
    assert env.client.get("/api/telegram/status").json()["state"] == "login"
    env.client.post("/api/telegram/login")
    first = poll(env, lambda st: st["qr_svg"] is not None)["qr_svg"]
    assert first.startswith("<svg") and "http" not in first.replace("http://www.w3.org", "")
    env.tg.outcomes.put_nowait("timeout")  # expired unscanned
    assert poll(env, lambda st: st["qr_svg"] not in (None, first))
    env.tg.outcomes.put_nowait("password")  # scanned, the account has 2FA
    assert poll(env, lambda st: st["state"] == "password")["qr_svg"] is None
    bad = env.client.post("/api/telegram/password", json={"password": "nope"})
    assert bad.status_code == 400
    ok = env.client.post("/api/telegram/password", json={"password": "pw-123-secret"})
    assert ok.status_code == 204
    assert env.client.get("/api/telegram/status").json()["state"] == "connected"
    assert env.tg.handler is not None  # receiving without a restart
    assert "pw-123-secret" not in caplog.text and "nope" not in caplog.text


def test_reconnect_does_not_double_the_cards(make_env: Callable[..., Env]) -> None:
    """Live bug 25.11: every sign-in event re-subscribed, one message gave two cards."""
    env = make_env()
    app = cast("FastAPI", env.client.app)
    ingest = cast("LiveIngest", app.state.hub.ingest)
    env.client.portal.call(ingest.attach, env.tg)  # pyright: ignore[reportOptionalMemberAccess]
    with env.ws() as ws:
        ws.receive_json()  # hello
    assert len(env.tg.handlers) == 1


def test_connecting_telegram_reads_no_history(make_env: Callable[..., Env]) -> None:
    env = make_env(authorized=True)  # startup: on_connected -> attach (style rule 6)
    assert env.tg.history_calls == [] and env.tg.lookups == []
