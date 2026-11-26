"""F16-2: exclusions are rows in SQLite and work at runtime, with no restart."""

from collections.abc import Callable

from nod.chat_rules import ChatRules
from tests.test_live import msg
from tests.test_series import Series
from tests.test_series import make_series as make_series  # fixture re-export


def call(env: Series, fn: Callable[..., object], *a: object) -> object:
    return env.client.portal.call(fn, *a)  # pyright: ignore[reportOptionalMemberAccess]


# tz: INV-6, F16-2
def test_rule_added_at_runtime_stops_the_next_message_before_the_llm(
    make_series: Callable[..., Series],
) -> None:
    env = make_series()
    rules = env.ingest.hub.rules  # pyright: ignore[reportAttributeAccessIssue]
    env.deliver(msg(msg_id=1, text="before"))
    env.clock.t = 30
    env.close()
    assert len(env.triaged) == 1  # the chat is read until the rule exists

    call(env, rules.set, "7", "block", "Amal")
    env.deliver(msg(msg_id=2, text="after"))
    env.clock.t = 100
    env.close()
    assert len(env.triaged) == 1 and len(env.rt.users) == 1  # no new triage, no agent run

    call(env, rules.clear, "7")  # and back
    env.deliver(msg(msg_id=3, text="again"))
    env.clock.t = 200
    env.close()
    assert len(env.triaged) == 2


def test_env_lists_seed_the_table_once(make_series: Callable[..., Series]) -> None:
    env = make_series(chat_blocklist=["amal"], group_allowlist=["team"])
    rules: ChatRules = env.ingest.hub.rules  # pyright: ignore[reportAttributeAccessIssue]
    assert call(env, rules.all) == {"amal": "block", "team": "allow"}
    call(env, rules.clear, "team")
    call(env, rules.seed)  # a restart: the cleared allow rule is not brought back
    assert call(env, rules.all) == {"amal": "block"}


# tz: INV-6
def test_blocklist_added_after_first_start_is_enforced(make_series: Callable[..., Series]) -> None:
    env = make_series()
    rules: ChatRules = env.ingest.hub.rules  # pyright: ignore[reportAttributeAccessIssue]
    s = env.ingest.hub.settings  # pyright: ignore[reportAttributeAccessIssue]
    s.chat_blocklist = ["late"]  # added to the settings after the first start, then a restart
    fresh = ChatRules(rules._db, s)  # pyright: ignore[reportPrivateUsage]
    call(env, fresh.seed)
    assert s.chat_blocklist == ["late"]
    call(env, fresh.set, "late", "allow", "Late")  # the phone cannot lift it
    call(env, fresh.clear, "late")
    assert s.chat_blocklist == ["late"] and call(env, fresh.all) == {"late": "block"}


# tz: INV-6
def test_rule_set_while_the_series_is_open_keeps_it_from_the_llm(
    make_series: Callable[..., Series],
) -> None:
    """Gate CP3: a chat excluded on the phone while its series waits for silence is dropped at
    close; nothing reaches triage or the agent (and the promise detector)."""
    env = make_series()
    rules = env.ingest.hub.rules  # pyright: ignore[reportAttributeAccessIssue]
    env.deliver(msg(msg_id=1, text="secret"))  # the series is open
    call(env, rules.set, "7", "block", "Amal")
    env.clock.t = 30
    env.close()
    assert env.triaged == [] and env.rt.users == []
