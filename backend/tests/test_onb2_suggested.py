"""Onb2: the 10 busiest private chats are offered; choosing them fills the first minute."""

from collections.abc import Callable

from nod.adapters.tg_client import Dialog, RecentMessage
from nod.chat_policy import ChatInfo
from tests.test_phone_api import _login  # pyright: ignore[reportPrivateUsage]
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export

SECRET = "SECRET-TEXT-OF-A-CHAT"


def _chats(s: Series) -> None:
    """Twelve private chats with 1..12 incoming messages (id 1 the quietest, 12 the busiest), and
    one chat of every kind that must never be offered however busy it is."""
    _login(s)
    rows: list[tuple[str, str, str, int, bool]] = [
        (str(i), "private", f"P{i}", i, False) for i in range(1, 13)
    ]
    rows += [
        ("40", "group", "Busy group", 20, False), ("41", "channel", "Busy channel", 20, False),
        ("42", "bot", "Busy bot", 20, False), ("43", "private", "Archived", 20, True),
    ]  # fmt: skip
    for cid, kind, title, n, archived in rows:
        s.tg.infos[cid] = ChatInfo(kind, int(cid), int(cid), ())  # type: ignore[arg-type]
        s.tg.all_dialogs.append(Dialog(cid, title, kind))  # type: ignore[arg-type]
        text = "Сколько стоит?" if cid == "12" else SECRET  # the busiest asks a price question
        s.tg.history[cid] = [RecentMessage("X", f"{text} {k}", False, k) for k in range(n)]
        if archived:
            s.tg.archived.add(cid)


# tz: F29-1
def test_ten_busiest_private_chats_with_counts_and_no_texts(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _chats(s)
    r = s.client.get("/m/api/privacy/suggested")
    assert r.status_code == 200
    got = r.json()
    assert [c["chat_id"] for c in got] == [str(i) for i in range(12, 2, -1)]  # 12..3, busiest first
    assert got[0] == {"chat_id": "12", "title": "P12", "count": 12}
    assert SECRET not in r.text  # names and numbers only


def test_without_telegram_nothing_is_suggested(make_series: Callable[..., Series]) -> None:
    s = make_series(no_tg=True)
    _login(s)
    assert s.client.get("/m/api/privacy/suggested").json() == []


# tz: F29-2
def test_first_minute_is_empty_without_a_choice_and_counted_on_the_chosen_chats(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _chats(s)
    c = s.client
    assert c.post("/m/api/privacy", json={"mode": "only_selected", "rules": []}).status_code == 204
    assert c.get("/m/api/onboarding/first-minute").json()["total"] == 0  # why the offer exists

    sugg = c.get("/m/api/privacy/suggested").json()
    rules = [{"kind": "chat", "chat_id": x["chat_id"], "effect": "allow", "title": x["title"]}
             for x in sugg]  # fmt: skip
    body = {"mode": "only_selected", "rules": rules}
    assert c.post("/m/api/privacy", json=body).status_code == 204
    d = c.get("/m/api/onboarding/first-minute").json()
    assert d["total"] == sum(x["count"] for x in sugg) == 75  # 12+11+...+3, per chat up to 20
    assert (d["would_answer"], d["not_needed"]) == (12, 63)  # chat 12 asks, the rest do not
