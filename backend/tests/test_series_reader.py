"""ChatReader on Telegram: policy first, then text and marks only."""

import pytest

from nod.adapters.tg_client import RecentMessage
from nod.chat_policy import ChatInfo
from nod.live import TelegramChatReader
from nod.settings import Settings
from tests.fake_tg import FakeTg


def setup(**kw: object) -> tuple[FakeTg, TelegramChatReader]:
    s = Settings(_env_file=None, mode="live", **kw)  # pyright: ignore[reportCallIssue,reportArgumentType]
    tg = FakeTg(authorized=True)
    tg.infos = {"7": ChatInfo("private", 7, 7, ("amal",)), "9": ChatInfo("bot", 9, 9, ())}
    tg.history = {
        "7": [RecentMessage("Amal", f"m{i}", False) for i in range(40)],
        "9": [RecentMessage("Bot", "hi", False)],
    }
    return tg, TelegramChatReader(tg, s, None)


@pytest.mark.anyio
async def test_reads_the_last_messages_capped() -> None:
    _tg, r = setup()
    got = await r.recent_messages("7", 100)
    assert len(got) == 30 and got[-1].text == "m39" and not got[-1].from_me


@pytest.mark.anyio
async def test_blocklisted_chat_costs_no_request() -> None:
    tg, r = setup(chat_blocklist=["@Amal"])
    assert await r.recent_messages("amal", 10) == []
    assert tg.lookups == []


@pytest.mark.anyio
async def test_chat_outside_the_policy_is_empty() -> None:
    _tg, r = setup()
    assert await r.recent_messages("9", 10) == []
