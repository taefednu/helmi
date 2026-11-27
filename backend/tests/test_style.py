import inspect
import logging
from types import SimpleNamespace
from typing import Any

import pytest
from telethon import types  # pyright: ignore[reportMissingTypeStubs]

from nod.adapters.tg_client import TelethonClient
from nod.chat_policy import ChatInfo
from nod.chat_rules import ChatRules
from nod.db import OWNER_ID, UserDb, open_db
from nod.settings import Settings
from nod.style import style_samples
from tests.fake_tg import FakeTg

SECRET = "my-private-style-text"


def cfg(**kw: Any) -> Settings:
    return Settings(_env_file=None, **kw)  # pyright: ignore[reportCallIssue]


def tg(own: list[str] | None = None) -> FakeTg:
    t = FakeTg(authorized=True)
    t.infos = {"7": ChatInfo("private", 7, 7, ("amal",)), "8": ChatInfo("private", 8, 8, ("bob",))}
    t.own_texts = {"7": own if own is not None else [SECRET]}
    return t


async def test_one_chat_only() -> None:  # rule 1
    t = tg()
    assert await style_samples(t, "7", cfg()) == [SECRET]
    assert t.history_calls == [("7", 50, 200)] and set(t.lookups) == {"7"}


async def test_limit_comes_from_settings_and_goes_to_the_request() -> None:  # rule 2
    t = tg([f"m{i}" for i in range(100)])
    assert len(await style_samples(t, "7", cfg())) == 50
    assert t.history_calls[-1][1] == 50
    got = await style_samples(t, "7", cfg(NOD_STYLE_MAX_MESSAGES=3, NOD_STYLE_SCAN_MESSAGES=9))
    assert len(got) == 3 and t.history_calls[-1] == ("7", 3, 9)


def _msg(text: str, out: bool = True, media: Any = None, action: Any = None) -> Any:
    return SimpleNamespace(raw_text=text, out=out, media=media, action=action)


def _telethon(msgs: list[Any]) -> tuple[TelethonClient, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []

    async def iter_messages(peer: Any, **kw: Any) -> Any:
        calls.append({"peer": peer, **kw})
        for m in msgs:
            yield m

    c = TelethonClient.__new__(TelethonClient)
    c._c = SimpleNamespace(iter_messages=iter_messages)  # pyright: ignore
    return c, calls


async def test_telethon_scan_is_bounded_and_limit_is_requested() -> None:  # rule 2
    c, calls = _telethon([_msg(f"m{i}") for i in range(10)])
    assert await c.my_recent_texts("7", 4, 30) == ["m0", "m1", "m2", "m3"]
    assert calls == [{"peer": 7, "limit": 30}]  # server-side cap, no unbounded paging


async def test_only_own_plain_text_is_kept() -> None:  # rule 3
    photo = types.MessageMediaPhoto()
    c, _ = _telethon([
        _msg("theirs", out=False), _msg("caption", media=photo), _msg("", media=photo),
        _msg("joined", action=object()), _msg("mine"),
        _msg("link text", media=types.MessageMediaWebPage(webpage=types.WebPageEmpty(id=1))),
    ])  # fmt: skip
    assert await c.my_recent_texts("7", 50, 200) == ["mine", "link text"]


def test_style_read_has_no_media_or_dialog_walk() -> None:  # rules 1 and 3
    src = inspect.getsource(TelethonClient.my_recent_texts)
    for bad in ("download_media", "iter_dialogs", "get_dialogs", "SearchGlobal", "GetDialogs"):
        assert bad not in src
    assert "download" not in inspect.getsource(style_samples)


async def test_blocklisted_chat_never_reaches_telegram() -> None:  # rule 4
    t = tg()
    assert await style_samples(t, "7", cfg(NOD_CHAT_BLOCKLIST="7")) == []
    assert await style_samples(t, "@Amal", cfg(NOD_CHAT_BLOCKLIST="amal")) == []
    assert t.lookups == [] and t.history_calls == []


async def test_blocklisted_by_username_or_policy_reads_no_history() -> None:  # rule 4
    t = tg()
    assert await style_samples(t, "7", cfg(NOD_CHAT_BLOCKLIST="amal")) == []  # by name
    t.infos["7"] = ChatInfo("group", 7, -7)  # a group outside the allowlist
    assert await style_samples(t, "7", cfg()) == []
    t.infos["7"] = ChatInfo("private", 7, 7)
    t.archived.add("7")
    assert await style_samples(t, "7", cfg()) == []
    assert t.history_calls == []


async def test_nothing_read_is_logged(caplog: pytest.LogCaptureFixture) -> None:  # rule 5
    caplog.set_level(logging.DEBUG)
    t = tg()
    assert await style_samples(t, "7", cfg()) == [SECRET]
    assert caplog.records and SECRET not in caplog.text
    assert "7" in caplog.text and "1 texts" in caplog.text


async def test_style_samples_follow_the_f27_rules_not_the_old_lists() -> None:
    """Mode "only selected" with nothing selected: a private chat is closed, no own text goes to
    the model (the old list projection would still let it through)."""
    t, s = tg(), cfg()
    rules = ChatRules(UserDb(await open_db(":memory:"), OWNER_ID), s)
    await rules.set_privacy("only_selected", [])
    assert await style_samples(t, "7", s, rules) == []
    assert t.history_calls == []  # nothing was even requested
