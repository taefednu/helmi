import json
import logging
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.adapters.gcal import GoogleCalendar
from nod.adapters.ports import PortNotConnected
from nod.app import build_ports, create_app
from nod.executor import Ports, execute
from nod.google_auth import SCOPES, GoogleTokens
from nod.settings import Settings
from tests.test_executor import EVENT, make

ACCESS, REFRESH, CODE = "ya29.ACCESS-SECRET", "1//REFRESH-SECRET", "4/CODE-SECRET"
START = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
END = datetime(2026, 11, 26, 11, 0, tzinfo=UTC)


def cfg(tmp_path: Path, **kw: Any) -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        db_path=":memory:",
        google_client_id="cid",
        google_client_secret="csecret",  # pyright: ignore[reportArgumentType]
        google_token_path=tmp_path / "secrets" / "google_token.json",
        **kw,
    )


class Google:
    """Fake Google: records requests, answers from a queue of (status, json) per URL path."""

    def __init__(self, *answers: tuple[int, dict[str, Any]]) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        status, body = self.answers.pop(0)
        return httpx.Response(status, json=body)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


TOKEN_OK = (200, {"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600})


def test_scopes_are_exactly_these_five() -> None:  # F8-2 (+ Gmail read and send, 29.11)
    assert set(SCOPES) == {
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/calendar.readonly",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
    }
    assert len(SCOPES) == 5


LOCAL_ORIGIN = {"Origin": "http://localhost:8787"}  # what the browser sends from our own page


def test_get_start_is_a_confirm_page_not_a_redirect_to_google(tmp_path: Path) -> None:
    """Opening /google/start by any route shows who it is for and waits for a tap."""
    with client(tmp_path, Google()) as c:
        r = c.get("/google/start")
    assert r.status_code == 200 and "location" not in r.headers
    assert "accounts.google.com" not in r.text and 'method="post"' in r.text
    assert "your Helmi" in r.text and "u1" not in r.text  # no Telegram: no name, never the id


def test_post_start_needs_our_own_origin(tmp_path: Path) -> None:
    with client(tmp_path, Google()) as c:
        assert c.post("/google/start").status_code == 403  # no Origin
        evil = {"Origin": "https://evil.example"}
        assert c.post("/google/start", headers=evil).status_code == 403
        ok = c.post("/google/start", headers=LOCAL_ORIGIN)
    assert ok.status_code == 302 and "accounts.google.com" in ok.headers["location"]


def client(tmp_path: Path, google: Google, host: str = "localhost:8787") -> TestClient:
    app = create_app(cfg(tmp_path), google_transport=google.transport)
    return TestClient(
        app, base_url=f"http://{host}", client=("127.0.0.1", 50000), follow_redirects=False
    )


def test_start_redirects_to_consent_with_pkce_and_offline(tmp_path: Path) -> None:
    with client(tmp_path, Google()) as c:
        r = c.post("/google/start", headers=LOCAL_ORIGIN)
    assert r.status_code == 302
    u = urlsplit(r.headers["location"])
    q = parse_qs(u.query)
    assert u.netloc == "accounts.google.com"
    assert q["scope"] == [" ".join(SCOPES)]
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert q["code_challenge_method"] == ["S256"] and q["state"][0]
    assert q["redirect_uri"] == ["http://localhost:8787/google/callback"]


def test_callback_saves_token_0600_and_logs_no_token(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:  # F8-1
    google = Google(TOKEN_OK)
    caplog.set_level(logging.DEBUG)
    with client(tmp_path, google) as c:
        state = parse_qs(
            urlsplit(c.post("/google/start", headers=LOCAL_ORIGIN).headers["location"]).query
        )["state"][0]
        r = c.get("/google/callback", params={"code": CODE, "state": state})
        assert r.status_code == 302 and r.headers["location"] == "/google/done"
        page = c.get("/google/done")
        assert "Google connected" in page.text
        # the state is single use
        assert c.get("/google/callback", params={"code": CODE, "state": state}).status_code == 400
    path = tmp_path / "secrets" / "google_token.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["refresh_token"] == REFRESH
    form = google.requests[0].content.decode()
    assert "code_verifier=" in form and "csecret" in form  # sent to Google, never logged
    for secret in (ACCESS, REFRESH, CODE, "csecret"):
        assert secret not in caplog.text


def test_callback_rejects_unknown_state_and_google_error(tmp_path: Path) -> None:
    google = Google()
    with client(tmp_path, google) as c:
        assert c.get("/google/callback", params={"code": CODE, "state": "nope"}).status_code == 400
        assert c.get("/google/callback", params={"error": "access_denied"}).status_code == 400
    assert google.requests == []


@pytest.mark.parametrize("path", ["/google/start", "/google/callback", "/google/done"])
def test_google_pages_refuse_non_local_host(tmp_path: Path, path: str) -> None:
    with client(tmp_path, Google(), host="evil.example") as c:
        assert c.get(path).status_code == 403


def tokens_with_file(tmp_path: Path, google: Google, expires_at: float = 9e12) -> GoogleTokens:
    s = cfg(tmp_path)
    s.google_token_path.parent.mkdir(parents=True)
    s.google_token_path.write_text(
        json.dumps({"access_token": ACCESS, "refresh_token": REFRESH, "expires_at": expires_at})
    )
    return GoogleTokens(s, google.transport)


async def test_create_event_sends_bearer_and_attendees(tmp_path: Path) -> None:
    google = Google((200, {"id": "abc"}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google))
    assert await cal.create_event("Sync", START, END, ["a@b.c"]) == "abc"
    req = google.requests[0]
    assert req.headers["authorization"] == f"Bearer {ACCESS}"
    body = json.loads(req.content)
    assert body["summary"] == "Sync" and body["attendees"] == [{"email": "a@b.c"}]
    assert body["start"]["dateTime"] == START.isoformat()


async def test_create_event_retries_once_with_same_id_and_409_means_done(tmp_path: Path) -> None:
    google = Google((500, {}), (409, {}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google))
    eid = await cal.create_event("Sync", START, END, None)
    ids = {json.loads(r.content)["id"] for r in google.requests}
    assert len(google.requests) == 2 and ids == {eid}


async def test_second_failure_propagates(tmp_path: Path) -> None:
    google = Google((500, {}), (500, {}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google))
    with pytest.raises(httpx.HTTPStatusError):
        await cal.create_event("Sync", START, END, None)


async def test_expired_token_is_refreshed_before_the_call(tmp_path: Path) -> None:
    google = Google((200, {"access_token": "NEW", "expires_in": 3600}), (200, {"id": "e"}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google, expires_at=0))
    await cal.create_event("Sync", START, END, None)
    assert "grant_type=refresh_token" in google.requests[0].content.decode()
    assert google.requests[1].headers["authorization"] == "Bearer NEW"
    saved = json.loads((tmp_path / "secrets" / "google_token.json").read_text())
    assert saved["refresh_token"] == REFRESH  # kept when Google does not repeat it


async def test_busy_parses_free_busy(tmp_path: Path) -> None:
    rows = [{"start": "2026-11-26T10:00:00Z", "end": "2026-11-26T10:30:00Z"}]
    google = Google((200, {"calendars": {"primary": {"busy": rows}}}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google))
    assert await cal.busy(START, END) == [(START, datetime(2026, 11, 26, 10, 30, tzinfo=UTC))]
    assert str(google.requests[0].url).endswith("/freeBusy")


async def test_upcoming_parses_events_and_skips_all_day_and_cancelled(tmp_path: Path) -> None:
    items = [
        {
            "id": "a", "summary": "Sync", "start": {"dateTime": "2026-11-26T10:00:00Z"},
            "attendees": [{"email": "sam@x.com"}, {"email": "b@x.com", "displayName": "Bek"}],
        },
        {"id": "b", "summary": "Holiday", "start": {"date": "2026-11-27"}},
        {"id": "c", "status": "cancelled", "start": {"dateTime": "2026-11-26T11:00:00Z"}},
    ]  # fmt: skip
    google = Google((200, {"items": items}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google))
    [ev] = await cal.upcoming(START, END)
    assert (ev.id, ev.title, ev.attendees) == ("a", "Sync", ["sam@x.com", "Bek"])
    assert google.requests[0].method == "GET" and "singleEvents=true" in str(google.requests[0].url)


async def test_without_token_calendar_says_google_not_connected(tmp_path: Path) -> None:
    for lang, phrase in (("ru", "Google не подключён"), ("en", "Google isn't connected")):
        s = cfg(tmp_path, NOD_LANG=lang)
        cal = GoogleCalendar(s, GoogleTokens(s, Google().transport))
        with pytest.raises(PortNotConnected, match=phrase):
            await cal.create_event("Sync", START, END, None)


def test_live_ports_have_no_fakes(tmp_path: Path) -> None:  # invariant 0.6
    live = cfg(tmp_path, mode="live")
    for ports in (build_ports(live), build_ports(live, None)):
        assert not isinstance(ports.telegram, FakeTelegram)
        assert not isinstance(ports.calendar, FakeCalendar)
    mock = build_ports(cfg(tmp_path, mode="mock"))
    assert isinstance(mock.telegram, FakeTelegram) and isinstance(mock.calendar, FakeCalendar)


async def test_live_card_without_links_fails_with_the_reason(tmp_path: Path) -> None:
    ports: Ports = build_ports(cfg(tmp_path, mode="live", NOD_LANG="ru"))
    res = await execute(make([EVENT]), ports)
    assert not res.ok and res.error == "Google не подключён"
    with pytest.raises(PortNotConnected, match="Telegram не подключён"):
        await ports.telegram.send_message("1", "x")


def test_executor_is_the_only_caller_of_create_event() -> None:  # INV-1
    callers = {
        p.name for p in Path("nod").rglob("*.py") if re.search(r"\.create_event\(", p.read_text())
    }
    assert callers == {"executor.py"}


async def test_event_id_follows_the_key_and_409_on_first_try_is_done(tmp_path: Path) -> None:
    google = Google((409, {}), (200, {"id": "x"}), (200, {"id": "y"}))
    cal = GoogleCalendar(cfg(tmp_path), tokens_with_file(tmp_path, google))
    a = await cal.create_event("Sync", START, END, None, "card1:1")  # lost answer: Google had it
    b = await cal.create_event("Sync", START, END, None, "card1:1")
    assert a == json.loads(google.requests[0].content)["id"]
    assert json.loads(google.requests[1].content)["id"] == a and b == "x"
    assert re.fullmatch(r"[a-v0-9]{5,1024}", a)
    other = await cal.create_event("Sync", START, END, None, "card1:2")
    assert other != a


PUBLIC = "https://quiet-fox.trycloudflare.com"


def tunnel_client(tmp_path: Path, google: Google) -> TestClient:
    app = create_app(cfg(tmp_path, public_url=PUBLIC), google_transport=google.transport)
    return TestClient(app, base_url=PUBLIC, client=("127.0.0.1", 50000), follow_redirects=False)


def test_redirect_uri_follows_the_host_and_exchange_uses_it(tmp_path: Path) -> None:
    google = Google(TOKEN_OK)
    with tunnel_client(tmp_path, google) as c:
        assert c.get("/google/start").status_code == 403  # tunnel without a phone session
        html = c.get("/m/link", headers={"Host": "localhost:8787"}).text
        k = re.search(r"/m\?k=([\w-]+)", html).group(1)  # pyright: ignore[reportOptionalMemberAccess]
        c.get(f"/m?k={k}")
        loc = c.post("/google/start", headers={"Origin": PUBLIC}).headers["location"]
        q = parse_qs(urlsplit(loc).query)
        assert q["redirect_uri"] == [f"{PUBLIC}/google/callback"]
        r = c.get("/google/callback", params={"code": CODE, "state": q["state"][0]})
        assert r.status_code == 302
        local = c.post(
            "/google/start", headers={"Host": "localhost:8787", "Origin": "http://localhost:8787"}
        ).headers["location"]
        assert parse_qs(urlsplit(local).query)["redirect_uri"] == [
            "http://localhost:8787/google/callback"
        ]
    assert quote(f"{PUBLIC}/google/callback", safe="") in google.requests[0].content.decode()


def test_google_pages_use_the_phone_look_and_show_no_paths() -> None:
    from nod.google_auth import _page, done_page  # pyright: ignore[reportPrivateUsage]
    from nod.phone_text import TEXT

    for lang in ("en", "ru"):
        for html in (done_page(lang), *(_page(lang, k) for k in ("g_off", "g_retry", "g_denied"))):
            assert "#0B0D0C" in html and "<header>" not in html  # /m look, not the laptop one
            assert "/m/connections" in html
        assert all("/google" not in TEXT[lang][k] for k in ("g_off", "g_retry", "g_denied"))
