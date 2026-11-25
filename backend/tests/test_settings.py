import pytest

from nod.settings import Settings


def test_chat_policy_lists_parse_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOD_GROUP_ALLOWLIST", " team_chat , -100123 ,, ")
    monkeypatch.setenv("NOD_CHAT_BLOCKLIST", "spammer")
    s = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert s.group_allowlist == ["team_chat", "-100123"]
    assert s.chat_blocklist == ["spammer"]


def test_chat_policy_lists_default_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOD_GROUP_ALLOWLIST", raising=False)
    monkeypatch.delenv("NOD_CHAT_BLOCKLIST", raising=False)
    s = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert s.group_allowlist == []
    assert s.chat_blocklist == []
