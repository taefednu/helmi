"""F16: the phone's exclusions list and pause switch (``/m/api``)."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import cast

from fastapi import Request

from nod.adapters.tg_client import Dialog
from nod.gateway import Hub
from nod.phone import require_phone
from nod.schemas import Item
from tests.test_live import msg
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export


async def _as_owner(request: Request) -> None:
    """Stands in for the phone session: the request belongs to the owner's hub (F25)."""
    request.state.hub = request.app.state.hub


def _login(s: Series) -> None:
    s.client.app.dependency_overrides[require_phone] = _as_owner  # type: ignore[attr-defined]


def _dialogs(s: Series) -> None:
    _login(s)
    s.tg.all_dialogs = [
        Dialog("7", "Amal", "private", ("amal",)),
        Dialog("-100500", "Team", "group"),
        Dialog("-1009", "News", "channel"),
        Dialog("12", "SomeBot", "bot"),
    ]


# tz: F16-2
def test_list_search_and_toggle_exclusions(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _dialogs(s)
    c = s.client
    rows = c.get("/m/api/chats").json()
    assert [r["chat_id"] for r in rows] == ["7", "-100500"]  # no channels, no bots
    assert all(set(r) == {"chat_id", "title", "kind", "rule"} for r in rows)  # no texts
    assert [r["title"] for r in c.get("/m/api/chats", params={"q": "tea"}).json()] == ["Team"]

    assert c.put("/m/api/chats/7/rule", json={"rule": "block", "title": "Amal"}).status_code == 204
    assert c.get("/m/api/chats").json()[0]["rule"] == "block"
    s.deliver(msg(msg_id=1, text="hi"))  # the new rule is live at once (INV-6)
    s.clock.t = 30
    s.close()
    assert s.triaged == []

    assert c.delete("/m/api/chats/7/rule").status_code == 204
    assert c.get("/m/api/chats").json()[0]["rule"] is None


def test_chats_list_without_telegram_is_503(make_series: Callable[..., Series]) -> None:
    s = make_series(no_tg=True)
    _login(s)
    assert s.client.get("/m/api/chats").status_code == 503


def test_phone_routes_are_closed_without_a_session_and_have_no_cors(
    make_series: Callable[..., Series],
) -> None:
    c = make_series().client
    for call in (
        c.get("/m/api/chats"), c.put("/m/api/chats/7/rule", json={"rule": "block"}),
        c.delete("/m/api/chats/7/rule"), c.get("/m/api/pause"),
        c.put("/m/api/pause", json={"paused": True}),
    ):  # fmt: skip
        assert call.status_code == 401
    r = c.get("/m/api/pause", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    pre = c.options(
        "/m/api/pause",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "PUT"},
    )
    assert "access-control-allow-origin" not in pre.headers
    ok = c.get("/api/status", headers={"Origin": "https://x.example"})
    assert ok.headers.get("access-control-allow-origin") == "*"  # the glasses API keeps CORS


# tz: F16-1
def test_pause_via_phone_survives_restart(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    hub: Hub = s.ingest.hub  # pyright: ignore[reportAttributeAccessIssue]
    assert s.client.get("/m/api/pause").json() == {"paused": False}
    assert s.client.put("/m/api/pause", json={"paused": True}).json() == {"paused": True}
    assert hub.agent == "paused"

    again = Hub(hub.db, hub.queue, hub.ports, hub.settings, hub.now)  # "restart", same database
    s.client.portal.call(again.load_pause)  # pyright: ignore[reportOptionalMemberAccess]
    assert again.agent == "paused"

    s.client.put("/m/api/pause", json={"paused": False})
    s.client.portal.call(again.load_pause)  # pyright: ignore[reportOptionalMemberAccess]
    assert again.agent == "live"


def _read(s: Series, marked: str, usernames: tuple[str, ...]) -> bool:
    from nod.chat_policy import ChatInfo, allowed

    async def not_archived() -> bool:
        return False

    info = ChatInfo("group", int(marked[4:]), int(marked), usernames)
    return s.client.portal.call(allowed, info, s.ingest.hub.settings, not_archived)  # type: ignore[attr-defined, union-attr]


# tz: INV-6
def test_phone_clear_removes_a_rule_stored_by_username(make_series: Callable[..., Series]) -> None:
    s = make_series(group_allowlist=["@team"])  # seeded by username
    _login(s)
    s.tg.all_dialogs = [Dialog("-100500", "Team", "group", ("team",))]
    c = s.client
    assert c.get("/m/api/chats").json()[0]["rule"] == "allow"
    assert _read(s, "-100500", ("team",))
    assert c.delete("/m/api/chats/-100500/rule").status_code == 204
    assert c.get("/m/api/chats").json()[0]["rule"] is None
    assert not _read(s, "-100500", ("team",))  # no longer read


# tz: INV-6
def test_unmarked_id_rule_shows_as_allowed(make_series: Callable[..., Series]) -> None:
    s = make_series(group_allowlist=["500"])  # the id without the -100 mark
    _login(s)
    s.tg.all_dialogs = [Dialog("-100500", "Team", "group")]
    assert s.client.get("/m/api/chats").json()[0]["rule"] == "allow"
    assert _read(s, "-100500", ())  # shown on <=> read


def test_agent_detail_lists_the_last_ten_errands_newest_first(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    hub: Hub = s.client.app.state.hub  # type: ignore[attr-defined]
    assert s.client.get("/m/api/agents/inbox").json()["recent_items"] == []
    for n in range(12):
        item = Item.model_validate(
            {
                "id": f"i{n:02}", "agent_id": "inbox", "title": f"Errand {n}", "line": "l",
                "state": "done", "was": "w", "now": "n",
                "updated_at": datetime(2026, 11, 26, 9, n, tzinfo=UTC),
            }
        )  # fmt: skip
        up = cast(Callable[[Item], Awaitable[None]], hub.items.upsert)  # pyright: ignore[reportUnknownMemberType]
        s.client.portal.call(up, item)  # pyright: ignore[reportOptionalMemberAccess]
    rows = s.client.get("/m/api/agents/inbox").json()["recent_items"]
    assert [r["title"] for r in rows] == [f"Errand {n}" for n in range(11, 1, -1)]
    assert set(rows[0]) == {"title", "state", "updated_at"}  # no chat text


# tz: F33
def test_reader_langs_on_the_phone(make_series: Callable[..., Series]) -> None:
    s = make_series(ui_lang="ru")
    _login(s)
    c = s.client
    got = c.get("/m/api/reader_langs").json()
    assert got["langs"] == ["ru"] and got["auto"] is True and got["all"] == ["ru", "en", "uz"]
    assert c.post("/m/api/reader_langs", json={"langs": ["en", "uz"]}).status_code == 204
    got = c.get("/m/api/reader_langs").json()
    assert got["langs"] == ["en", "ru", "uz"] and got["auto"] is False  # ui_lang always counts
    assert c.put("/m/api/reader_langs", json={"langs": ["de"]}).status_code == 422
