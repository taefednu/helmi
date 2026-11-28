"""Sign-in from the Even plugin without a pairing code: a public endpoint hands out a token of a
waiting user whose own Telegram link takes phone, code and password (never the owner's one).

Live mode on fakes; session files under tmp_path, the real ``secrets/`` is never touched.
"""

from collections.abc import Callable, Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from nod.adapters.tg_client import TgClient
from nod.app import create_app
from nod.db import OWNER_ID
from nod.live import LiveIngest
from nod.settings import Settings
from nod.users import Users
from tests.fake_tg import FakeTg
from tests.test_multiuser import BotApi, Clock

OWNER_TG = 777  # FakeTg.owner_id: the account the owner's hub is signed in with


class World:
    def __init__(self, c: TestClient, tgs: dict[str, FakeTg]) -> None:
        self.c, self.tgs = c, tgs
        self.users: Users = c.app.state.users  # type: ignore[attr-defined]

    def run(self, fn: Callable[..., Any], *a: Any) -> Any:
        return self.c.portal.call(fn, *a)  # type: ignore[union-attr]

    def signin(self) -> str:
        r = self.c.post("/api/plugin/signin")
        assert r.status_code == 201
        return r.json()["token"]

    def user_of(self, token: str) -> str | None:
        hub = self.run(self.users.hub_for_token, token)
        return None if hub is None else hub.user_id

    def cookie(self, uid: str) -> dict[str, str]:
        """A phone session of the user (Bearer for /m/api is another change's business)."""

        async def go() -> str | None:
            return await self.users.redeem_link(await self.users.issue_link(uid))

        return {"Cookie": f"helmi_phone={self.run(go)}"}

    def tg(self, uid: str) -> FakeTg:
        self.run(self.users.hub, uid)
        return self.tgs[uid]

    def post(self, uid: str, path: str, body: dict[str, str]) -> Any:
        return self.c.post(path, json=body, headers=self.cookie(uid))

    def rows(self) -> list[Any]:
        return self.run(self.users.all)


@pytest.fixture
def make(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Callable[..., World]]:
    monkeypatch.chdir(tmp_path)
    clients: list[TestClient] = []
    sessions: dict[str, Path] = {}

    def build(account: int = 555, **over: Any) -> World:
        s = Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            mode="live", db_path=tmp_path / "n.sqlite", expiry_check_seconds=3600,
            telegram_bot_token="T", public_url="https://h.example",
            telegram_session_path=tmp_path / "secrets" / "nod.session",
            google_token_path=tmp_path / "secrets" / "google_token.json",
            tg_send_delay_min_ms=0, tg_send_delay_max_ms=0, **over,
        )  # fmt: skip
        tgs = {OWNER_ID: FakeTg(authorized=True)}
        tgs[OWNER_ID].phone = "+10000000001"

        def factory(uid: str, st: Settings) -> TgClient:
            tgs[uid] = tg = FakeTg(authorized=False)  # a plugin user is not signed in yet
            tg.owner_id, tg.phone = account, "+10000000002"
            st.telegram_session_path.parent.mkdir(parents=True, exist_ok=True)
            st.telegram_session_path.touch()
            sessions[uid] = st.telegram_session_path
            return tg

        clock = Clock()
        app = create_app(
            s, clock, ingest_factory=lambda hub: LiveIngest(hub, None), tg_client=tgs[OWNER_ID],
            tg_factory=factory, bot_transport=httpx.MockTransport(BotApi()),
        )  # fmt: skip
        c = TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000))
        c.__enter__()
        clients.append(c)
        w = World(c, tgs)
        w.sessions = sessions  # type: ignore[attr-defined]
        w.clock = clock  # type: ignore[attr-defined]
        return w

    yield build
    for c in clients:
        c.__exit__(None, None, None)


def sessions_of(w: World) -> dict[str, Path]:
    return w.sessions  # type: ignore[attr-defined, no-any-return]


def test_signin_gives_a_token_of_a_waiting_user(make: Callable[..., World]) -> None:
    w = make()
    token = w.signin()
    uid = w.user_of(token)
    assert uid is not None and uid != OWNER_ID
    row = next(u for u in w.rows() if u.id == uid)
    assert row.pending and row.tg_user_id is None


def test_per_minute_limit(make: Callable[..., World]) -> None:
    w = make(plugin_signin_per_minute=2)
    for _ in range(2):
        w.signin()
    assert w.c.post("/api/plugin/signin").status_code == 429
    assert len([u for u in w.rows() if u.pending]) == 2  # the refused call made nobody


def test_plugin_has_its_own_daily_limit(make: Callable[..., World]) -> None:
    w = make(new_users_per_day=5, plugin_signins_per_day=1)
    w.signin()
    r = w.c.post("/api/plugin/signin")
    assert (r.status_code, r.json()) == (429, {"code": "full"})
    assert w.run(w.users.new_today) == 0  # the bot's room is untouched


def test_plugin_limit_defaults_to_the_bots_number(make: Callable[..., World]) -> None:
    w = make(new_users_per_day=1)
    w.signin()
    assert w.c.post("/api/plugin/signin").status_code == 429


def test_signed_in_plugin_user_counts_for_the_bot(make: Callable[..., World]) -> None:
    w = make(account=555)
    uid = w.user_of(w.signin())
    assert uid is not None
    w.run(w.users.claim_tg_user, uid, 555)  # signed in: no longer waiting
    assert w.run(w.users.new_today) == 1


def test_abandoned_waiting_user_is_erased_with_its_token(make: Callable[..., World]) -> None:
    w = make(plugin_pending_ttl_min=60)
    old = w.signin()
    uid = w.user_of(old)
    assert uid is not None
    session = sessions_of(w)[uid]
    w.clock.t += timedelta(minutes=61)  # type: ignore[attr-defined]
    fresh = w.signin()  # the next sign-in sweeps
    r = w.c.get("/m/api/chats", headers={"Authorization": f"Bearer {old}"})
    assert r.status_code == 401
    assert w.user_of(old) is None
    assert w.run(w.users.hub, uid) is None
    assert not session.exists()
    assert w.user_of(fresh) is not None  # a fresh waiting user lives
    assert len(w.rows()) == 2  # the owner and the fresh one


def test_signed_in_user_is_not_erased(make: Callable[..., World]) -> None:
    w = make(account=555)
    token = w.signin()
    uid = w.user_of(token)
    assert uid is not None
    w.run(w.users.claim_tg_user, uid, 555)
    w.clock.t += timedelta(minutes=300)  # type: ignore[attr-defined]
    w.signin()
    assert w.user_of(token) == uid


def test_phone_and_code_go_to_the_new_users_link(make: Callable[..., World]) -> None:
    w = make(account=555)
    uid = w.user_of(w.signin())
    assert uid is not None
    # the owner's fake would refuse this number: it can only succeed on the new user's link
    r = w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
    assert r.status_code == 204
    assert w.run(w.users.hub, uid).link._code_hash == "H1"  # pyright: ignore[reportPrivateUsage]
    assert w.run(w.users.hub, OWNER_ID).link._code_hash is None  # pyright: ignore
    r = w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
    assert r.status_code == 204
    row = next(u for u in w.rows() if u.id == uid)
    assert (row.pending, row.tg_user_id) == (False, 555)
    assert w.tgs[uid].authorized and not w.tgs[OWNER_ID].logged_out


def test_wrong_code_and_2fa_password(make: Callable[..., World]) -> None:
    w = make(account=555)
    uid = w.user_of(w.signin())
    assert uid is not None
    w.tg(uid).needs_2fa = True
    w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
    bad = w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "0"})
    assert (bad.status_code, bad.json()["message"]) == (400, "wrong_code")
    w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
    st = w.c.get("/m/api/telegram/state", headers=w.cookie(uid)).json()
    assert st["state"] == "password"
    assert w.post(uid, "/m/api/telegram/password", {"password": "right"}).status_code == 204
    assert next(u for u in w.rows() if u.id == uid).tg_user_id == 555


def test_existing_account_takes_the_token_and_the_duplicate_goes(
    make: Callable[..., World],
) -> None:
    w = make(account=OWNER_TG)
    w.run(w.users.hub, OWNER_ID)  # the owner's hub signs in: its Telegram id is stored
    token = w.signin()
    uid = w.user_of(token)
    assert uid is not None and uid != OWNER_ID
    session = sessions_of(w)[uid]
    assert session.exists()
    w.post(uid, "/m/api/telegram/phone", {"phone": "+10000000002"})
    r = w.post(uid, "/m/api/telegram/code", {"phone": "+10000000002", "code": "12345"})
    assert r.status_code == 204
    assert w.user_of(token) == OWNER_ID  # same token, now the owner's
    assert [u.id for u in w.rows()] == [OWNER_ID]  # the waiting duplicate is gone
    assert w.tgs[uid].logged_out
    assert not session.exists()  # the temporary session file is removed
    assert w.run(w.users.hub, uid) is None


def test_owner_telegram_endpoints_stay_local_only(make: Callable[..., World]) -> None:
    w = make()
    for path, body in (
        ("/api/telegram/phone", {"phone": "+10000000001"}),
        ("/api/telegram/code", {"phone": "+10000000001", "code": "12345"}),
        ("/api/telegram/password", {"password": "x"}),
    ):
        assert w.c.post(path, json=body, headers={"x-forwarded-for": "1.2.3.4"}).status_code == 403
        bad_host = w.c.post(path, json=body, headers={"host": "h.example"})
        assert bad_host.status_code == 403
    assert w.tgs[OWNER_ID].authorized and w.run(w.users.hub, OWNER_ID).link._code_hash is None  # pyright: ignore
