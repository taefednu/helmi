"""F16: the phone's exclusions list and pause switch (``/m/api``)."""

from collections.abc import Callable

from nod.adapters.tg_client import Dialog
from nod.gateway import Hub
from tests.test_live import msg
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export


def _dialogs(env: Series) -> None:
    env.tg.all_dialogs = [
        Dialog("7", "Amal", "private", ("amal",)),
        Dialog("-100500", "Team", "group"),
        Dialog("-1009", "News", "channel"),
        Dialog("12", "SomeBot", "bot"),
    ]


# tz: F16-2
def test_list_search_and_toggle_exclusions(make_series: Callable[..., Series]) -> None:
    env = make_series()
    _dialogs(env)
    c = env.client
    rows = c.get("/m/api/chats").json()
    assert [r["chat_id"] for r in rows] == ["7", "-100500"]  # no channels, no bots
    assert all(set(r) == {"chat_id", "title", "kind", "rule"} for r in rows)  # no texts
    assert [r["title"] for r in c.get("/m/api/chats", params={"q": "tea"}).json()] == ["Team"]

    assert c.put("/m/api/chats/7/rule", json={"rule": "block", "title": "Amal"}).status_code == 204
    assert c.get("/m/api/chats").json()[0]["rule"] == "block"
    env.deliver(msg(msg_id=1, text="hi"))  # the new rule is live at once (INV-6)
    env.clock.t = 30
    env.close()
    assert env.triaged == []

    assert c.delete("/m/api/chats/7/rule").status_code == 204
    assert c.get("/m/api/chats").json()[0]["rule"] is None


def test_chats_list_without_telegram_is_503(make_series: Callable[..., Series]) -> None:
    assert make_series(no_tg=True).client.get("/m/api/chats").status_code == 503


# tz: F16-1
def test_pause_via_phone_survives_restart(make_series: Callable[..., Series]) -> None:
    env = make_series()
    hub: Hub = env.ingest.hub  # pyright: ignore[reportAttributeAccessIssue]
    assert env.client.get("/m/api/pause").json() == {"paused": False}
    assert env.client.put("/m/api/pause", json={"paused": True}).json() == {"paused": True}
    assert hub.agent == "paused"

    again = Hub(hub.db, hub.queue, hub.ports, hub.settings, hub.now)  # "restart", same database
    env.client.portal.call(again.load_pause)  # pyright: ignore[reportOptionalMemberAccess]
    assert again.agent == "paused"

    env.client.put("/m/api/pause", json={"paused": False})
    env.client.portal.call(again.load_pause)  # pyright: ignore[reportOptionalMemberAccess]
    assert again.agent == "live"
