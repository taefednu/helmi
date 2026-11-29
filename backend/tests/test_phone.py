"""Phone page: one-time link, session cookie, public-host guards. No network."""

import logging
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nod.app import create_app
from nod.gateway import RedactTokenFilter
from nod.phone import COOKIE
from nod.settings import Settings

PUBLIC = "https://quiet-fox.trycloudflare.com"
LOCAL = {"Host": "localhost:8787"}


class Clock:
    def __init__(self) -> None:
        self.t = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t


def cfg(tmp_path: Path, **kw: object) -> Settings:
    kw.setdefault("public_url", PUBLIC)
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        mode="mock",
        db_path=tmp_path / "nod.sqlite",
        public_url_file=tmp_path / "public_url",
        google_token_path=tmp_path / "secrets" / "google_token.json",
        **kw,  # pyright: ignore[reportArgumentType]
    )


def make(tmp_path: Path, clock: Clock | None = None, **kw: object) -> TestClient:
    app = create_app(cfg(tmp_path, **kw), now=clock or Clock())
    return TestClient(app, base_url=PUBLIC, client=("127.0.0.1", 50000), follow_redirects=False)


def issue(c: TestClient) -> str:
    html = c.get("/m/link", headers=LOCAL).text
    return re.search(r"/m\?k=([\w-]+)", html).group(1)  # pyright: ignore[reportOptionalMemberAccess]


def test_link_is_single_use_and_sets_secure_cookie(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        k = issue(c)
        r = c.get(f"/m?k={k}")
        assert r.status_code == 303 and r.headers["location"] == "/m"
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
        assert "max-age=2592000" in cookie  # 30 days
        assert c.get("/m").status_code == 200
        c.cookies.clear()
        assert c.get(f"/m?k={k}").status_code == 403  # already used


def test_link_expires_after_ttl(tmp_path: Path) -> None:
    clock = Clock()
    with make(tmp_path, clock) as c:
        k = issue(c)
        clock.t += timedelta(minutes=10, seconds=1)
        assert c.get(f"/m?k={k}").status_code == 403
        assert COOKIE not in c.cookies


def test_session_expires_after_30_days(tmp_path: Path) -> None:
    clock = Clock()
    with make(tmp_path, clock) as c:
        c.get(f"/m?k={issue(c)}")
        assert c.get("/m/api/status").status_code == 200
        clock.t += timedelta(days=30, seconds=1)
        assert c.get("/m/api/status").status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/m/api/status"), ("POST", "/m/api/telegram/qr"), ("GET", "/m/telegram/open")],
)
def test_phone_apis_need_the_cookie(tmp_path: Path, method: str, path: str) -> None:
    with make(tmp_path) as c:
        assert c.request(method, path).status_code == 401
        assert c.get("/m").status_code == 401
        c.cookies.set(COOKIE, "forged")
        assert c.request(method, path).status_code == 401


def test_apis_work_with_session_and_cookie_is_stored_hashed(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        k = issue(c)
        r = c.get(f"/m?k={k}")
        session = c.cookies[COOKIE]
        assert c.get("/m/api/status").json() == {"telegram": False, "google": False}
        c.app.state.tg_link.state, c.app.state.tg_link.qr_url = "login", "tg://login?token=abc"  # type: ignore[attr-defined]
        o = c.get("/m/telegram/open")
        assert o.status_code == 302 and o.headers["location"] == "tg://login?token=abc"
        assert "<svg" in c.post("/m/api/telegram/qr").json()["qr_svg"]
    assert COOKIE in r.headers["set-cookie"]
    db = sqlite3.connect(tmp_path / "nod.sqlite")
    rows = [h for (h,) in db.execute("SELECT hash FROM phone_sessions")]
    links = list(db.execute("SELECT hash FROM phone_links"))
    assert len(rows) == 1 and rows[0] != session and len(rows[0]) == 64
    assert links == [] and k not in str(rows)


@pytest.mark.parametrize("path", ["/pair", "/telegram", "/m/link", "/api/telegram/status"])
def test_laptop_only_pages_are_closed_via_the_public_host(tmp_path: Path, path: str) -> None:
    with make(tmp_path) as c:
        c.get(f"/m?k={issue(c)}")  # even a signed-in phone
        assert c.get(path).status_code == 403
        # a tunnel request that lies about Host is still refused
        assert c.get(path, headers={**LOCAL, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
        assert c.get(path, headers={**LOCAL, "Cf-Connecting-Ip": "1.2.3.4"}).status_code == 403


def test_link_page_uses_the_tunnel_else_the_laptop_address(tmp_path: Path) -> None:
    with make(tmp_path, public_url="") as c:  # no tunnel (the replay demo): the laptop itself
        r = c.get("/m/link", headers=LOCAL)
        assert r.status_code == 200 and "://localhost:8787/m?k=" in r.text  # the Host it came on
    (tmp_path / "public_url").write_text(PUBLIC + "\n")  # the file tunnel.sh writes
    with make(tmp_path, public_url="") as c:
        assert PUBLIC + "/m?k=" in c.get("/m/link", headers=LOCAL).text


def test_write_from_a_foreign_origin_is_refused(tmp_path: Path) -> None:  # CSRF
    with make(tmp_path) as c:
        c.get(f"/m?k={issue(c)}")  # signed in
        url = "/m/api/facts/x/confirm"
        evil = c.post(url, headers={"Origin": "https://evil.example"})
        assert evil.status_code == 403
        assert c.post(url, headers={"Origin": PUBLIC}).status_code != 403  # same origin
        assert c.post(url).status_code != 403  # no Origin header (not a browser form)


def test_k_is_redacted_in_logs() -> None:
    rec = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, "GET /m?k=SECRET-1 HTTP/1.1", (), None
    )
    assert RedactTokenFilter().filter(rec)
    assert "SECRET-1" not in rec.getMessage() and "k=***" in rec.getMessage()
    rec = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "GET %s"', ("h", "/m?k=SECRET-2"), None
    )
    RedactTokenFilter().filter(rec)
    assert "SECRET-2" not in rec.getMessage()
