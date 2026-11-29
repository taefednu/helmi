"""F28 at flow level (E2E-14): 20 group messages -> 8 cards + one digest; the reply goes to the
source message; a group the privacy rules do not allow costs nothing. No sleeps but short polls."""

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from nod.adapters.tg_client import Folder
from nod.agent.spec import AgentSpec
from nod.chat_policy import ChatInfo
from nod.chat_rules import PrivacyRule
from tests.test_agents_cp4 import spec_json
from tests.test_live import frames_until, msg
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export

DATA = json.loads((Path(__file__).parent / "fixtures" / "groups_20.json").read_text())
CHAT = ChatInfo("group", 1001, -1001, ())
CARD_IDS = {m["msg_id"] for m in DATA["messages"] if m["expect"] == "card"}
NOW0 = datetime(2026, 11, 27, 9, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.t = NOW0

    def __call__(self) -> datetime:
        return self.t


class Group:
    """One test setup: the series env, the app clock, and what the group code asked for."""

    def __init__(self, env: Series, clock: Clock, members: int | None) -> None:
        self.env, self.clock, self.members = env, clock, members
        self.prompts: list[str] = []  # what the digest model was asked
        self.asked = 0  # questions about the number of members (Telegram requests)

    async def digest(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return "Обсудили релиз и обед"

    async def count(self) -> int | None:
        self.asked += 1
        return self.members

    def call(self, fn: Any, *args: Any) -> Any:
        return self.env.client.portal.call(fn, *args)  # pyright: ignore[reportOptionalMemberAccess]

    def feed(self) -> None:
        for m in DATA["messages"]:
            reply = m.get("reply_to_sender_id")

            async def rs(r: str | None = reply) -> str | None:
                return r

            self.env.deliver(
                msg(
                    chat=CHAT,
                    chat_title=DATA["chat"]["title"],
                    sender_name=m["sender_name"],
                    msg_id=m["msg_id"],
                    text=m["text"],
                    sender_id=m["sender_id"],
                    member_count=self.count,
                    reply_sender_id=rs,
                )
            )

    def wait_cards(self, n: int) -> list[dict[str, Any]]:
        for _ in range(200):
            if len(q := self.env.queue()) >= n:
                return q
            time.sleep(0.05)
        return self.env.queue()


def _setup(make: Callable[..., Series], members: int | None = 30, **kw: Any) -> Group:
    clock = Clock()
    kw.setdefault("group_allowlist", ["-1001"])
    env = make(now=clock, **kw)
    env.tg.infos["-1001"] = CHAT
    env.tg.owner_id = int(DATA["me"]["user_id"])
    env.tg.profile = (DATA["me"]["username"], tuple(DATA["me"]["names"]))
    g = Group(env, clock, members)
    env.ingest.digest_fn = g.digest
    spec = AgentSpec.model_validate(
        spec_json("Счета", scope={"kind": "topic", "topic": " ".join(DATA["agent_watch"])})
    )
    g.call(env.ingest.hub.book.create, spec, "phone", NOW0)  # the agent_watch words come from here
    return g


# tz: F28-1, F28-2, F28-3, F28-5, E2E-14
def test_twenty_messages_make_eight_cards_and_one_digest(
    make_series: Callable[..., Series],
) -> None:
    g = _setup(make_series)
    env = g.env
    g.feed()
    cards = g.wait_cards(8)
    assert len(cards) == 8 and len(env.rt.users) == 8
    assert {c["actions"][0]["reply_to"] for c in cards} == CARD_IDS  # each on its own message
    assert len(env.triaged) == 8  # a card still goes the ordinary way: triage, then the agent
    assert g.asked == 0  # picked by hand: Telegram is not asked for the members
    # the reply goes to the source message
    card = next(c for c in cards if c["actions"][0]["reply_to"] == 3)
    url = f"/api/cards/{card['id']}/approve?token={env.token}"
    assert env.client.post(url, json={"version": 1}).status_code == 202
    g.clock.t += timedelta(seconds=10)  # the undo window runs on the app clock
    g.call(env.ingest.hub.run_due)
    for _ in range(200):
        if env.tg.sent:
            break
        time.sleep(0.05)
    assert [(c, r) for c, _, r in env.tg.sent] == [("-1001", 3)]
    g.call(env.ingest.group_tick)
    assert g.prompts == []  # not yet 2 h
    g.clock.t = NOW0 + timedelta(hours=2, minutes=1)
    with env.ws() as ws:
        ws.receive_json()
        g.call(env.ingest.group_tick)
        got = frames_until(ws, "group.digest")[-1]["payload"]
    assert len(g.prompts) == 1 and "10 messages" in g.prompts[0] and "8 messages" in g.prompts[0]
    assert got["chat_id"] == "-1001" and got["title"] == "Команда" and got["mentions"] == 8
    assert got["line"] == "Команда: Обсудили релиз и обед Waiting for you: 8"
    g.call(env.ingest.group_tick)
    assert len(g.prompts) == 1  # the window is closed: not twice


# tz: F28-3 (product rule: a group summary is never a card of a personal agent)
def test_group_digest_is_an_inbox_item_not_a_card_of_any_agent(
    make_series: Callable[..., Series],
) -> None:
    g = _setup(make_series)
    hub = g.env.ingest.hub
    g.feed()
    g.wait_cards(8)
    queue_before = g.env.queue()
    g.clock.t = NOW0 + timedelta(hours=3)
    g.call(g.env.ingest.group_tick)
    items = g.call(hub.items.list_for_hello, hub.now())
    assert [(i.id, i.agent_id) for i in items] == [("gd--1001", "inbox")]
    assert g.env.queue() == queue_before  # the summary adds no card at all


# tz: F27-2, INV-6
def test_group_the_rules_do_not_allow_costs_nothing(make_series: Callable[..., Series]) -> None:
    g = _setup(make_series, group_allowlist=[])
    g.call(g.env.ingest.hub.rules.set_privacy, "only_selected", [])
    g.feed()
    g.clock.t = NOW0 + timedelta(hours=3)
    g.call(g.env.ingest.group_tick)
    assert g.env.queue() == [] and g.env.rt.users == [] and g.prompts == []
    assert g.asked == 0  # not even a question to Telegram about the group


# tz: F28 (a silent drop in a group must leave a line: id and kind only, never the text)
def test_group_message_leaves_a_kind_line_without_text(
    make_series: Callable[..., Series], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    g = _setup(make_series)
    g.feed()
    g.wait_cards(8)
    assert "group chat=-1001 message 1 -> " in caplog.text
    assert DATA["messages"][0]["text"] not in caplog.text


# tz: F28-4
def test_big_group_is_read_only_when_picked_by_hand(make_series: Callable[..., Series]) -> None:
    g = _setup(make_series, members=500, group_allowlist=[])
    g.env.tg.folder_list = [Folder(1, "Helmi", frozenset({"-1001"}))]
    rules = g.env.ingest.hub.rules
    g.call(rules.set_privacy, "helmi_folder", [])
    g.feed()  # allowed through the folder only: 500 members are over the limit
    assert g.asked and g.env.queue() == [] and g.env.rt.users == []
    g.call(rules.set_privacy, "helmi_folder", [PrivacyRule("chat", "-1001", "allow", "Команда")])
    g.feed()  # picked by hand
    assert len(g.wait_cards(8)) == 8


# tz: F27, F28
def test_stop_reading_erases_the_digest_and_the_window(
    make_series: Callable[..., Series],
) -> None:
    g = _setup(make_series)
    hub = g.env.ingest.hub
    g.feed()
    g.wait_cards(8)
    g.clock.t = NOW0 + timedelta(hours=3)
    g.call(g.env.ingest.group_tick)

    async def rows() -> tuple[int, int]:
        async with hub.db.execute(
            "SELECT COUNT(*) n FROM group_digests WHERE user_id=?", (hub.db.uid,)
        ) as cur:
            row = await cur.fetchone()
        return (row["n"] if row else -1), len(await hub.items.list_for_hello(hub.now()))

    assert g.call(rows) == (1, 1)
    g.call(hub.stop_reading, "-1001", "Команда")
    assert g.call(rows) == (0, 0)


# tz: F27-2, INV-6
def test_group_excluded_while_the_window_is_open_gets_no_digest(
    make_series: Callable[..., Series],
) -> None:
    g = _setup(make_series)
    g.feed()
    g.wait_cards(8)
    g.call(g.env.ingest.hub.rules.set_privacy, "only_selected", [])  # the allowlist is gone too
    g.env.ingest.hub.settings.group_allowlist.clear()
    g.call(g.env.ingest.hub.rules._refresh)  # pyright: ignore[reportPrivateUsage]
    g.clock.t = NOW0 + timedelta(hours=3)
    g.call(g.env.ingest.group_tick)
    assert g.prompts == []  # the window is dropped without a model call
