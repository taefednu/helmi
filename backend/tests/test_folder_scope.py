"""A Telegram folder as an agent zone: spec, membership, trial, factory words, phone list."""

from collections.abc import Callable
from typing import cast

from fastapi import FastAPI

from nod.adapters.tg_client import Dialog, Folder
from nod.agent.spec import AgentSpec, Scope, scope_line
from nod.chat_policy import ChatInfo
from nod.chat_rules import ChatRules, PrivacyRule
from nod.trial import trial
from tests.test_agents_cp4 import _login, builder, draft_json, spec_json  # pyright: ignore[reportPrivateUsage]
from tests.test_factory_v2 import spec_of, trial_world
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export

FOLDERS = [
    Folder(1, "Клиенты", frozenset({"2"}), frozenset({"group"}), frozenset({"-5"})),
    Folder(2, "Другое", frozenset({"3"})),
]


async def _folders() -> list[Folder]:
    return FOLDERS


async def _rules() -> ChatRules:
    _, _, rules, _ = await trial_world()
    rules.folders = _folders
    return rules


def test_scope_round_trips_and_an_old_agent_loads() -> None:
    sc = Scope(kind="folder", folder_id=7, folder_title="Клиенты")
    assert Scope.model_validate_json(sc.model_dump_json()) == sc
    old = Scope.model_validate({"kind": "chats", "chat_ids": ["1"], "chat_names": [], "topic": ""})
    assert old.folder_id is None and old.folder_title == ""
    assert scope_line("ru", sc) == "Папка «Клиенты»" and scope_line("en", sc) == "Folder “Клиенты”"


async def test_membership_by_id_by_kind_and_exclusion() -> None:
    rules = await _rules()
    assert await rules.folders_of(ChatInfo("private", 2, 2)) == {1}  # listed id
    assert await rules.folders_of(ChatInfo("group", 9, -9)) == {1}  # kind flag
    assert await rules.folders_of(ChatInfo("group", 5, -5)) == frozenset()  # excluded
    assert await rules.folders_of(ChatInfo("private", 3, 3)) == {2}
    assert await rules.folders_of(ChatInfo("private", 4, 4)) == frozenset()


async def test_the_trial_counts_only_the_chats_of_the_folder() -> None:
    tg, reader, _, _ = await trial_world()
    rules = await _rules()

    async def judge(spec: AgentSpec, texts: list[str]) -> list[int]:
        return list(range(len(texts)))

    async def dialogs(query: str, limit: int) -> list[Dialog]:
        return await tg.list_dialogs(query, limit)

    spec = spec_of("A", scope={"kind": "folder", "folder_id": 1, "folder_title": "Клиенты"})
    res = await trial(spec, dialogs, reader, judge, None, rules.folders_of)
    assert tg.read == ["2"] and {e.chat for e in res.examples} == {"Omar"}  # chat 2 only


async def test_the_folder_trial_looks_past_the_latest_40_chats() -> None:
    """Live 29.11: a folder's chats were not among the latest 40 dialogs, the trial saw none."""
    tg, reader, _, _ = await trial_world()
    rules = await _rules()
    asked: list[int] = []

    async def judge(spec: AgentSpec, texts: list[str]) -> list[int]:
        return []

    async def dialogs(query: str, limit: int) -> list[Dialog]:
        asked.append(limit)
        return await tg.list_dialogs(query, limit)

    spec = spec_of("A", scope={"kind": "folder", "folder_id": 1, "folder_title": "Клиенты"})
    await trial(spec, dialogs, reader, judge, None, rules.folders_of)
    assert asked == [200]


async def test_a_chat_name_that_is_a_folder_title_becomes_the_folder_scope(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    hub = cast("FastAPI", s.client.app).state.hub
    hub.rules.folders = _folders
    chats = spec_json(
        scope={"kind": "chats", "chat_ids": [], "topic": "", "chat_names": ["клиенты"]}
    )
    hub.ctl.builder = builder(draft_json(spec=chats))[0]
    d = await hub.ctl.draft("x")
    assert d.spec.scope.kind == "folder" and d.spec.scope.folder_id == 1
    assert d.understood.where == "Folder “Клиенты”"


def test_the_phone_lists_folders(make_series: Callable[..., Series]) -> None:
    s = make_series()
    _login(s)
    cast("FastAPI", s.client.app).state.hub.rules.folders = _folders
    assert s.client.get("/m/api/folders").json() == [
        {"id": 1, "title": "Клиенты"},
        {"id": 2, "title": "Другое"},
    ]


async def test_picking_a_folder_lets_helmi_read_its_groups_but_a_deny_stays() -> None:
    """Decision 29.11: choosing a folder as an agent's zone is the consent to read it."""
    rules = await _rules()

    async def not_archived() -> bool:
        return False

    group = ChatInfo("group", 9, -9)  # in «Клиенты» by the group kind flag
    assert not await rules.permits(group, not_archived)
    await rules.allow_folder(1, "Клиенты")
    assert await rules.permits(group, not_archived)
    await rules.set_privacy("all_except", [PrivacyRule("folder", "2", "deny", "Другое")])
    await rules.allow_folder(2, "Другое")  # the user's deny is not overwritten
    assert not await rules.permits(ChatInfo("private", 3, 3), not_archived)
