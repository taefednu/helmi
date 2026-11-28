"""The Even plugin shows /m with the glasses token (phone-in-plugin.md §2). No network."""

from pathlib import Path
from typing import cast

from fastapi.testclient import TestClient

from nod.gateway import Hub
from nod.users import Users
from tests.test_phone import issue, make

OK = {"Authorization": "Bearer tok"}
NOPE = {"Authorization": "Bearer nope"}


def _only_tok(c: TestClient) -> None:
    """mock mode maps every token to the owner; make an unknown one unknown, like live."""
    users = cast(Users, c.app.state.users)  # type: ignore[attr-defined]
    real = users.hub_for_token

    async def only(token: str | None) -> Hub | None:
        return await real(token) if token == "tok" else None

    users.hub_for_token = only  # type: ignore[method-assign]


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
