"""The Even plugin shows /m with the glasses token (phone-in-plugin.md §2). No network."""

import re
from pathlib import Path
from typing import cast

from fastapi.testclient import TestClient

from nod.db import OWNER_ID
from nod.gateway import Hub
from nod.phone import COOKIE
from nod.users import Users
from tests.test_phone import PUBLIC, issue, make

OK = {"Authorization": "Bearer tok"}
NOPE = {"Authorization": "Bearer nope"}


def _only_tok(c: TestClient) -> None:
    """mock mode maps every token to the owner; make an unknown one unknown, like live."""
    users = cast(Users, c.app.state.users)  # type: ignore[attr-defined]

    async def only(token: str | None) -> Hub | None:
        return await users.hub(OWNER_ID) if token == "tok" else None

    users.hub_for_token = only  # type: ignore[method-assign]
    c.app.state.settings.mode = "live"  # type: ignore[attr-defined]  # a token is trusted in live only


def test_bearer_opens_pages_and_api(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        _only_tok(c)
        assert c.get("/m").status_code == 401  # nothing at all: still closed
        assert c.get("/m", headers=OK).status_code == 200
        assert c.get("/m/memory", headers=OK).status_code == 200
        assert c.get("/m/api/agents", headers=OK).status_code == 200
        assert c.get("/m", headers=NOPE).status_code == 401
        assert c.get("/m/api/agents", headers=NOPE).status_code == 401
        c.get(f"/m?k={issue(c)}")  # the cookie path works as before
        assert c.get("/m/memory").status_code == 200


def test_bearer_renders_data_through_api_get(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        _only_tok(c)
        detail = c.get("/m/api/agents/inbox", headers=OK).json()
        page = c.get("/m/agents/inbox", headers=OK)  # rendered from _api_get of the same route
        assert page.status_code == 200 and detail["name"] in page.text


def test_write_origin_check_cookie_vs_bearer(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        _only_tok(c)
        url = "/m/api/facts/x/confirm"
        evil = {"Origin": "https://evil.example"}
        assert c.post(url, headers={**evil, **OK}).status_code != 403
        assert c.post(url, headers={**evil, **NOPE}).status_code == 401
        c.get(f"/m?k={issue(c)}")
        assert c.post(url, headers=evil).status_code == 403  # cookie path unchanged


def test_cors_for_phone_routes_only_with_authorization(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        o = {"Origin": "http://localhost:5173"}
        pre = c.options(
            "/m/api/agents",
            headers={
                **o,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,ngrok-skip-browser-warning",
            },
        )
        assert pre.status_code == 204 and "access-control-allow-origin" in pre.headers
        assert "access-control-allow-origin" in c.get("/m", headers={**o, **OK}).headers
        assert "access-control-allow-origin" not in c.get("/m/memory", headers=o).headers


def test_google_from_the_plugin_by_a_one_time_link(tmp_path: Path) -> None:
    """The browser has no Authorization: the plugin asks for a one-time link to /google/start."""
    with make(tmp_path, google_client_id="cid") as c:
        _only_tok(c)
        assert c.get("/m/api/google/link").status_code == 401
        assert c.get("/m/api/google/link", headers=NOPE).status_code == 401
        url = c.get("/m/api/google/link", headers=OK).json()["url"]
        assert url.startswith("https://quiet-fox.trycloudflare.com/m?k=")
        assert url.endswith("&next=/google/start")
        assert c.get("/google/start", headers=OK).status_code == 200  # Bearer is accepted
        assert c.get("/google/start").status_code == 403
        r = c.get(url.removeprefix(PUBLIC))  # the browser: no header, the link is the key
        assert r.status_code == 303 and r.headers["location"] == "/google/start"
        assert COOKIE in r.cookies
        assert c.get(url.removeprefix(PUBLIC)).status_code == 403  # one time


def test_a_link_without_next_still_meets_the_google_confirm_page(tmp_path: Path) -> None:
    """The attacker's link carries no ``next``; the session it makes still needs the tap."""
    with make(tmp_path, google_client_id="cid") as c:
        c.get(f"/m?k={issue(c)}")
        page = c.get("/google/start")
        assert page.status_code == 200 and "location" not in page.headers
        assert "accounts.google.com" not in page.text and 'method="post"' in page.text


def test_a_link_does_not_swap_the_session_of_another_user_silently(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        users = cast(Users, c.app.state.users)  # type: ignore[attr-defined]
        c.get(f"/m?k={issue(c)}")  # this browser is the owner
        other = c.portal.call(users.create_pending, None, None)  # type: ignore[union-attr]
        k = c.portal.call(users.issue_link, other)  # type: ignore[union-attr]
        page = c.get(f"/m?k={k}")
        assert page.status_code == 200 and "Switch account" in page.text
        assert COOKIE not in page.cookies and 'action="/m/link/confirm?k=' in page.text
        action = re.search(r'action="([^"]+)"', page.text).group(1).replace("&amp;", "&")  # type: ignore[union-attr]
        assert c.post(action, headers={"Origin": "https://evil.example"}).status_code == 403
        assert c.post(action).status_code == 403
        ok = c.post(action, headers={"Origin": PUBLIC})
        assert ok.status_code == 303 and COOKIE in ok.cookies


def test_google_note_is_there_before_the_button(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        _only_tok(c)
        for path in ("/m/connections", "/m/memory"):
            html = c.get(path, headers=OK).text
            assert html.index("data-inapp") < html.index('href="/google/start"'), path


def test_mock_bearer_is_not_for_the_tunnel(tmp_path: Path) -> None:
    """mock maps any token to the owner, so a token over the tunnel (x-forwarded-for) is refused."""
    with make(tmp_path) as c:
        assert c.get("/m", headers=OK).status_code == 401  # the test client's host is the tunnel's
