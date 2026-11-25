"""tz-v2 CP1.5 criteria that had no test proving them with a spy on the LLM side.
Other ids are mapped to existing tests in docs/STATUS.md. Fake clock, no sleep, no network."""

from collections.abc import Callable

import pytest

from nod.adapters.tg_client import IncomingMessage
from nod.chat_policy import ChatInfo
from tests.test_live import FakeStt, frames_until, msg
from tests.test_series import PHOTO, Series, look, photo_series
from tests.test_series import make_series as make_series  # fixture re-export


async def _yes() -> bool:
    return True


def test_tz_f2_5_voice_reaches_the_agent_as_a_marked_transcript(
    make_series: Callable[..., Series],
) -> None:
    env = make_series(FakeStt("call me back"))
    env.deliver(msg(text="", voice_seconds=7))
    env.clock.t = 30
    env.close()
    (user,) = env.rt.users
    assert 'type="voice" seconds="7">call me back<' in user


@pytest.mark.parametrize(
    "m",
    [
        msg(chat=ChatInfo("group", 9, -9, ("team",))),  # group outside the allowlist
        msg(chat=ChatInfo("bot", 9, 9)),
        msg(chat=ChatInfo("channel", 9, -1009)),
        msg(chat=ChatInfo("private", 1, 1, is_self=True)),
        msg(is_archived=_yes),
        msg(service=True),
        msg(),  # chat 7, blocklisted below
    ],
    ids=["group", "bot", "channel", "saved", "archived", "service", "blocklist"],
)
def test_tz_inv6_excluded_chat_reaches_no_llm_call(
    make_series: Callable[..., Series], m: IncomingMessage
) -> None:
    env = make_series(FakeStt(), chat_blocklist=["amal"])
    env.deliver(m)
    env.clock.t = 100
    env.close()
    assert env.triaged == [] and env.rt.users == [] and env.queue() == []
    # control: the spy is live, an allowed chat does reach it
    env.deliver(msg(chat=ChatInfo("private", 8, 8, ("rustam",)), chat_title="Rustam"))
    env.clock.t = 200
    env.close()
    assert len(env.triaged) == 1 and len(env.rt.users) == 1


def test_tz_inv9_photo_bytes_reach_no_llm_call_before_look(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    with env.ws() as ws:
        ws.receive_json()
        card = photo_series(env, ws)
        stale = env.client.portal.call(  # pyright: ignore[reportOptionalMemberAccess]
            env.ingest.look, card["id"], card["version"] + 1
        )
        assert stale is False
        assert all(not i for i in env.rt.images)  # no image in any LLM call so far
        assert not any(PHOTO in repr(t).encode() for t in env.triaged)
        look(ws, card)  # control: the explicit action is what sends the bytes
        frames_until(ws, "card.update")
        frames_until(ws, "card.update")
    assert [i.data for i in env.rt.images[-1]] == [PHOTO]
