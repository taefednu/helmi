"""The user answered a chat himself: its pending reply card leaves the glasses."""

from collections.abc import Callable

from tests.test_live import msg
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export


def _out(s: Series, **kw: object) -> None:
    for h in s.tg.out_handlers:
        s.client.portal.call(h, msg(**kw))  # pyright: ignore[reportOptionalMemberAccess]


def test_own_message_withdraws_only_that_chats_pending_card(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    s.seed_card("7")
    s.seed_card("8")
    _out(s)  # chat 7
    assert [c["actions"][0]["chat_id"] for c in s.queue()] == ["8"]


def test_own_message_withdraws_even_when_paused(make_series: Callable[..., Series]) -> None:
    s = make_series()
    s.seed_card("7")
    s.ingest.hub.agent = "paused"
    _out(s)
    assert s.queue() == []
