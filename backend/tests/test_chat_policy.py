from typing import Any

from nod.chat_policy import ChatInfo, ChatKind, allowed
from nod.settings import Settings


def cfg(**kw: Any) -> Settings:
    return Settings(_env_file=None, **kw)  # pyright: ignore[reportCallIssue]


def chat(kind: ChatKind, id: int = 7, marked: int | None = None, *names: str, me: bool = False):
    return ChatInfo(kind, id, id if marked is None else marked, names, me)


async def no() -> bool:
    return False


async def yes() -> bool:
    return True


async def boom() -> bool:
    raise AssertionError("archive lookup must come last")


async def test_private_allowed_unless_blocked_or_archived() -> None:
    c = chat("private", 7, None, "Amal")
    assert await allowed(c, cfg(), no)
    assert not await allowed(c, cfg(), yes)  # archived
    for entry in ("@amal", "AMAL", "7"):
        assert not await allowed(c, cfg(chat_blocklist=[entry]), no)


async def test_groups_only_from_allowlist_by_username_or_id() -> None:
    g = chat("group", 55, -10055, "team_chat")
    assert not await allowed(g, cfg(), no)
    assert await allowed(g, cfg(group_allowlist=["team_chat"]), no)
    assert await allowed(g, cfg(group_allowlist=["-10055"]), no)
    assert await allowed(g, cfg(group_allowlist=["55"]), no)
    assert not await allowed(g, cfg(group_allowlist=["55"]), yes)


async def test_blocklist_beats_allowlist() -> None:
    g = chat("group", 55, -10055, "team_chat")
    s = cfg(group_allowlist=["team_chat"], chat_blocklist=["-10055"])
    assert not await allowed(g, s, no)


async def test_never_bots_channels_service_or_saved_messages() -> None:
    s = cfg(group_allowlist=["1"])
    for c in (
        chat("bot", 1),
        chat("channel", 1, -1001),
        chat("service", 1),
        chat("private", 1, me=True),
    ):
        assert not await allowed(c, s, boom)  # rejected before the archive lookup
