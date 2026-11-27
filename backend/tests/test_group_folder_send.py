import time
from collections.abc import Callable
from datetime import timedelta

from nod.adapters.tg_client import Folder
from nod.chat_rules import PrivacyRule
from tests.test_groups_flow import _setup  # pyright: ignore[reportPrivateUsage]
from tests.test_series import Series
from tests.test_series import make_series as make_series


def test_reply_to_a_group_allowed_by_folder_is_sent(make_series: Callable[..., Series]) -> None:
    g = _setup(make_series, group_allowlist=[])
    env = g.env
    env.tg.folder_list = [Folder(9, "Team", frozenset({"-1001"}))]
    rule = PrivacyRule("folder", "9", "allow", "Team")
    g.call(env.ingest.hub.rules.set_privacy, "all_except", [rule])
    g.feed()
    cards = g.wait_cards(8)
    assert len(cards) == 8, len(cards)
    card = next(c for c in cards if c["actions"][0]["reply_to"] == 3)
    url = f"/api/cards/{card['id']}/approve?token={env.token}"
    assert env.client.post(url, json={"version": 1}).status_code == 202
    g.clock.t += timedelta(seconds=10)
    g.call(env.ingest.hub.run_due)
    for _ in range(60):
        if env.tg.sent:
            break
        time.sleep(0.05)
    st = [c for c in env.queue() if c["id"] == card["id"]]
    print("SENT", env.tg.sent, "STATUS", st)
    assert env.tg.sent, "reply to a folder-allowed group was not sent"
