"""MCP endpoint for the user's other AIs: personal keys, two tools, revocation. No network."""

import base64
import logging
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from nod import mcp
from nod.adapters.fake import FakeDrive
from nod.phone_text import TEXT
from tests.test_phone import PUBLIC
from tests.test_phone_pages import google_on, phone


@pytest.fixture(autouse=True)
def _fresh_limits() -> None:  # pyright: ignore[reportUnusedFunction]
    mcp._calls.clear()  # pyright: ignore[reportPrivateUsage]


def new_key(c: TestClient, label: str = "Claude") -> tuple[str, str]:
    r = c.post("/m/api/mcp-keys", json={"label": label})
    assert r.status_code == 200
    return r.json()["id"], r.json()["key"]


def rpc(c: TestClient, key: str, method: str, params: dict[str, Any] | None = None) -> Any:
    return c.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={"authorization": f"Bearer {key}"},
    )


def add(c: TestClient, key: str, name: str, payload: str) -> Any:
    args = {"name": name, "content_base64": payload}
    return rpc(c, key, "tools/call", {"name": "add_file", "arguments": args}).json()["result"]


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_tools_list_shows_exactly_two_tools_and_add_list_work(tmp_path: Path) -> None:
    google_on(tmp_path)
    with phone(tmp_path) as c:
        _, key = new_key(c)
        init = rpc(c, key, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
        assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
        tools = rpc(c, key, "tools/list").json()["result"]["tools"]
        assert sorted(t["name"] for t in tools) == ["add_file", "list_files"]
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        got = rpc(
            c, key, "tools/call",
            {"name": "add_file",
             "arguments": {"name": "../x/notes.txt", "content_base64": b64(b"hello"),
                           "mime": "text/plain"}},
        ).json()["result"]  # fmt: skip
        assert got["isError"] is False and "https://" in got["content"][0]["text"]
        folder = next(i for i, f in drive.files.items() if f["name"] == "Files")
        stored = [f for f in drive.files.values() if f["parent"] == folder]
        assert [(f["name"], f["bytes"]) for f in stored] == [("notes.txt", b"hello")]
        listed = rpc(c, key, "tools/call", {"name": "list_files"}).json()["result"]
        assert "notes.txt" in listed["content"][0]["text"]
        other = rpc(c, key, "tools/call", {"name": "send_message", "arguments": {}}).json()
        assert other["error"]["code"] == -32602  # no tool beyond the two


def test_unknown_missing_and_revoked_keys_are_401(tmp_path: Path) -> None:
    google_on(tmp_path)
    with phone(tmp_path) as c:
        kid, key = new_key(c)
        assert rpc(c, key, "tools/list").status_code == 200
        assert rpc(c, "hlm_wrong", "tools/list").status_code == 401
        assert c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
        assert c.delete(f"/m/api/mcp-keys/{kid}").status_code == 204
        r = rpc(c, key, "tools/list")
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
        assert c.get("/m/api/mcp-keys").json() == []  # the list shows live keys only
        assert c.delete(f"/m/api/mcp-keys/{kid}").status_code == 404


def test_key_management_needs_the_phone_session(tmp_path: Path) -> None:
    google_on(tmp_path)
    c = phone(tmp_path)
    _, key = new_key(c)
    c.cookies.clear()
    try:
        assert c.post("/m/api/mcp-keys", json={}).status_code == 401
        assert c.get("/m/api/mcp-keys").status_code == 401
        assert rpc(c, key, "ping").status_code == 200  # the key itself is the other way in
    finally:
        c.__exit__(None, None, None)


def test_key_is_returned_once_and_never_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    google_on(tmp_path)
    caplog.set_level(logging.DEBUG)
    with phone(tmp_path) as c:
        kid, key = new_key(c)
        add(c, key, "s.txt", b64(b"TOPSECRET"))
        rpc(c, "hlm_wrong", "tools/list")
        listing = c.get("/m/api/mcp-keys").text
        assert key not in listing and kid in listing
        assert key not in c.get("/m/memory").text
    for secret in (key, "TOPSECRET", "hlm_wrong"):
        assert secret not in caplog.text
    assert kid in caplog.text  # the id is what a log line may carry


def test_oversize_and_bad_base64_are_error_results_and_store_nothing(tmp_path: Path) -> None:
    google_on(tmp_path)
    with phone(tmp_path, ui_lang="ru") as c:
        c.app.state.settings.upload_max_mb = 1  # type: ignore[attr-defined]
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        _, key = new_key(c)
        r = add(c, key, "big.bin", b64(b"x" * (1024 * 1024 + 1)))  # just over: a tool error
        assert r["isError"] is True
        assert r["content"][0]["text"] == TEXT["ru"]["files_big"].format(n=1)
        args = {"name": "big.bin", "content_base64": "x" * 3_000_000}  # far over: never parsed
        resp = rpc(c, key, "tools/call", {"name": "add_file", "arguments": args})
        assert resp.status_code == 413
        bad = add(c, key, "a", "!!")
        assert bad["isError"] is True
        assert not any(f["name"] in ("big.bin", "a") for f in drive.files.values())


def test_rate_limit_is_per_key(tmp_path: Path) -> None:
    with phone(tmp_path) as c:
        _, a = new_key(c, "a")
        _, b = new_key(c, "b")
        codes = [rpc(c, a, "ping").status_code for _ in range(mcp.RATE_PER_MIN + 1)]
        assert codes[-1] == 429 and set(codes[:-1]) == {200}
        assert rpc(c, b, "ping").status_code == 200


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_memory_page_offers_keys_with_the_address(tmp_path: Path, lang: str) -> None:
    google_on(tmp_path)
    with phone(tmp_path, ui_lang=lang) as c:
        html = c.get("/m/memory").text
    x = TEXT[lang]
    assert f"{PUBLIC}/mcp" in html and x["ai_create"] in html and x["ai_once"] in html
    assert 'id="made"' in html and "Bearer" in html
