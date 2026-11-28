# Cyrillic phrases of the user
"""F30 agent factory v2: the interview (limits, order, assumed), the persona, the temper, the
trial run. A scripted model, no network, no sleeping."""

import json
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from nod.adapters.tg_client import Dialog, RecentMessage
from nod.agent.factory import (
    COMPLEX_MAX,
    HEROES,
    PARTS_PATH,
    ROOKIE,
    FactoryDraft,
    Persona,
    finish,
    load_parts,
    make_persona,
    pick_hero,
    plan,
    reroll,
    seed_of,
    start,
)
from nod.agent.runtime import AgentError
from nod.agent.spec import AgentSpec, Builder, FactoryRaw, PersonaHint, prompt_extra
from nod.agents import AgentBook, temper_say
from nod.chat_policy import ChatInfo
from nod.chat_rules import ChatRules
from nod.db import OWNER_ID, UserDb, open_db
from nod.live import TelegramChatReader
from nod.phrases import t
from nod.settings import Settings
from nod.trial import EXAMPLES_MAX, trial
from tests.fake_tg import FakeTg
from tests.test_agent_support import FakeClient, reply, text
from tests.test_agents_cp4 import spec_json

NOW = datetime(2026, 11, 27, 9, tzinfo=UTC)
KEYS = load_parts()


def q(slot: str, n: int = 2, **opt: Any) -> dict[str, Any]:
    return {
        "slot": slot,
        "text": f"q-{slot}",
        "options": [{"label": f"{slot}{i}", **(opt if i == 0 else {})} for i in range(n)],
    }


def raw_json(
    complexity: str = "simple",
    questions: list[dict[str, Any]] | None = None,
    assumed: list[str] | None = None,
    persona: dict[str, Any] | None = None,
    **spec: Any,
) -> str:
    return json.dumps(
        {
            "spec": spec_json(**spec),
            "understood": {"does": "Отвечаю про цены"},
            "assumed": ["scope", "allowed_actions", "when_to_call", "rules"]
            if assumed is None
            else assumed,
            "complexity": complexity,
            "questions": questions or [],
            "persona": persona or {"temper": "friendly", "role": "seller"},
        }
    )


def calls(b: Builder) -> list[dict[str, Any]]:
    return cast("Any", b)._client.messages.calls  # the scripted client's log


def builder(*bodies: str) -> Builder:
    client = FakeClient(*[reply(text(b), stop="end_turn") for b in bodies])
    return Builder(client, "sonnet")  # type: ignore[arg-type]


ALL = [q("never"), q("when"), q("allowed"), q("where")]
FIVE = [*ALL, q("other")]  # the model's order is wrong on purpose


# tz: F30-1 (golden: five phrases, a scripted model: the branching and the limits, not the model)
@pytest.mark.parametrize(
    ("phrase", "body", "slots"),
    [
        ("Ответь Алине, что я позже", raw_json("simple", [], []), []),
        ("Агент для клиентов", raw_json("simple", ALL), ["where"]),  # 4 offered, 1 allowed
        (
            "Сводка по рабочим чатам",
            raw_json("complex", ALL),
            ["where", "allowed", "when", "never"],
        ),
        (  # the user said when to call: that slot is not asked
            "Клиенты: жалобы сразу мне",
            raw_json("complex", ALL, ["scope", "allowed_actions", "rules"]),
            ["where", "allowed", "never"],
        ),
        (  # the same slot twice, and more than five in all: one per slot, five at most
            "Большой агент",
            raw_json("complex", [*FIVE, q("where"), q("when"), q("never"), q("other")]),
            ["where", "allowed", "when", "never", "other"],
        ),
    ],
)
async def test_five_phrases_ask_the_right_slots(phrase: str, body: str, slots: list[str]) -> None:
    d = await start(builder(body), phrase)
    assert [x.slot for x in d.questions] == slots  # most important first
    assert len(d.questions) <= (1 if d.complexity == "simple" else COMPLEX_MAX)
    assert all(len(x.options) >= 2 for x in d.questions)  # every question has variants
    FactoryDraft.model_validate(d.model_dump())  # the wire holds


def test_a_complex_phrase_never_exceeds_five() -> None:
    raw = FactoryRaw.model_validate_json(raw_json("complex", ALL))
    raw = raw.model_copy(update={"questions": raw.questions * 3})
    assert len(plan(raw)) <= COMPLEX_MAX


async def test_one_question_with_a_single_option_is_refused_by_the_schema() -> None:
    one = raw_json("complex", [q("where", n=1)])
    with pytest.raises(AgentError):
        await start(builder(one), "x")


# tz: F30-2
async def test_enough_at_any_step_keeps_every_guess_marked() -> None:
    d = await start(builder(raw_json("complex", ALL)), "x")
    assert [x.slot for x in d.questions] == ["where", "allowed", "when", "never"]
    left = {0: ["scope", "allowed_actions", "when_to_call", "rules"], 2: ["when_to_call", "rules"]}
    for answered, assumed in left.items():  # «enough» before the first question, after two
        fin = finish("ru", d, [0] * answered)
        assert fin.spec.instruction == d.spec.instruction  # the agent exists, with its defaults
        assert fin.assumed == assumed  # what was not answered stays «(предположил)»
    assert finish("ru", d, []).assumed == d.assumed


async def test_an_answer_clears_its_slot_and_a_skip_does_not() -> None:
    body = raw_json(
        "complex",
        [
            q("where", scope={"kind": "chats", "chat_names": ["Работа"]}),
            q("allowed", allowed_actions=["reply", "fact"]),
            q("when", when_to_call="цена выше 1000"),
            q("never", rule="не обещать скидки"),
        ],
    )
    d = await start(builder(body), "x")
    fin = finish("ru", d, [0, 0, None, 0])
    assert fin.spec.scope.kind == "chats" and fin.spec.scope.chat_names == ["Работа"]
    assert fin.spec.allowed_actions == ["reply", "fact"]
    assert "не обещать скидки" in fin.spec.rules and "без извинений" in fin.spec.rules
    assert fin.spec.when_to_call == d.spec.when_to_call  # skipped: the default
    assert set(fin.assumed) == {"when_to_call"}  # the rest were answered
    assert "Работа" in fin.understood.where  # «Понял так» is rebuilt from the answers
    assert finish("ru", d, [99, -1]).spec == d.spec  # unknown options keep the default


async def test_rule_cap_and_duplicates() -> None:
    d = await start(
        builder(
            raw_json(
                "complex", [q("never", rule="без извинений")], rules=[f"r{i}" for i in range(10)]
            )
        ),
        "x",
    )
    assert len(finish("ru", d, [0]).spec.rules) == 10


async def test_the_questions_language_is_the_ui_language() -> None:
    b = builder(raw_json())
    b.set_lang("en")
    await b.factory("x", KEYS)
    call = calls(b)[0]
    assert "Interface language: English" in str(call["system"])
    assert "MOST IMPORTANT FIRST" in str(call["system"]) and "head:" in str(call["system"])


# ── persona ──────────────────────────────────────────────────────────────────────────────
def test_parts_keys_come_from_parts_json() -> None:
    raw = json.loads(PARTS_PATH.read_text())["parts"]
    assert KEYS == {k: list(raw[k]) for k in KEYS} and set(KEYS) == {
        "head",
        "mouth",
        "eyes",
        "top",
        "prop",
    }


def test_a_hero_by_role_then_the_first_free_then_rookie() -> None:
    assert pick_hero("scout", set()) == "scout"
    assert pick_hero("scout", {"scout"}) == "seller"  # the first free
    assert pick_hero("owl", {"seller", "scout"}) == "owl"
    assert pick_hero("other", set()) == "seller"
    assert pick_hero("scout", set(HEROES)) == ROOKIE


def test_the_persona_is_a_hero_for_a_role_and_built_otherwise() -> None:
    hero = make_persona(PersonaHint(role="secretary", temper="business"), "Встречи", set(), [])
    assert (hero.avatar.kind, hero.avatar.key, hero.temper) == ("hero", "secretary", "business")
    built = make_persona(PersonaHint(), "Юрист", set(), [])
    assert built.avatar.kind == "built" and built.avatar.parts is not None
    assert all(v in KEYS[k] for k, v in built.avatar.parts.items())
    assert built.name_ru == "Юрист" and built.name_en == "Юрист"


# tz: F31b-2
def test_a_made_up_key_is_dropped_and_the_face_comes_from_the_seed() -> None:
    hint = PersonaHint.model_validate({"parts": {"head": "dragon", "top": "crown", "prop": "key"}})
    p = make_persona(hint, "Юрист", set(), [])
    assert p.avatar.parts is not None
    assert p.avatar.parts["head"] in KEYS["head"] and p.avatar.parts["head"] != "dragon"
    assert p.avatar.parts["top"] == "crown" and p.avatar.parts["prop"] == "key"  # valid ones stay
    assert make_persona(hint, "Юрист", set(), []) == p  # deterministic (no salted hash())
    assert seed_of("Юрист") == seed_of("юрист")


def test_a_built_face_is_never_the_face_of_a_living_agent() -> None:
    first = make_persona(PersonaHint(), "A", set(), [])
    assert first.avatar.parts is not None
    again = make_persona(PersonaHint(), "A", set(), [first.avatar.parts])
    assert again.avatar.parts != first.avatar.parts


def test_all_heroes_taken_gives_a_built_face_never_a_question_mark() -> None:
    p = make_persona(PersonaHint(role="seller"), "Клиенты", set(HEROES), [])
    assert p.avatar.kind == "built" and p.avatar.key is None


def test_another_one_walks_the_free_heroes_then_builds() -> None:
    p = make_persona(PersonaHint(role="seller"), "Клиенты", set(), [])
    seen = [p.avatar]
    for _ in range(len(HEROES) + 2):
        taken = {a.key for a in seen if a.kind == "hero" and a.key} - {p.avatar.key}
        p = reroll(p, taken, [])
        assert p.avatar != seen[-1]
        seen.append(p.avatar)
    assert seen[1].kind == "hero" and seen[1].key == "scout"
    assert seen[-1].kind == "built" and seen[-1].parts is not None
    parts = [a.parts for a in seen if a.parts]
    assert len(parts) == len({json.dumps(x, sort_keys=True) for x in parts})  # new each time


# ── the book: persona storage ────────────────────────────────────────────────────────────
async def book_of(lang: str = "ru") -> AgentBook:
    return AgentBook(UserDb(await open_db(":memory:"), OWNER_ID), lang)  # type: ignore[arg-type]


def spec_of(name: str, **kw: Any) -> AgentSpec:
    return AgentSpec.model_validate(spec_json(name, **kw))


async def test_the_persona_is_stored_with_the_agent_and_two_heroes_never_repeat() -> None:
    book = await book_of()
    p = make_persona(PersonaHint(role="seller", temper="grumpy"), "A", set(), [])
    a = await book.create(spec_of("A"), "phone", NOW, p)
    assert a.persona == p
    b = await book.create(spec_of("B"), "phone", NOW, p)  # the same hero again: changed
    assert b.persona is not None and b.persona.avatar != p.avatar and b.persona.temper == "grumpy"
    heroes, faces = await book.taken()
    assert "seller" in heroes and len(heroes) + len(faces) == 2
    assert await book.delete(a.id)
    assert (await book.taken())[0] != heroes  # the hero is free again
    assert (await book.get(b.id)) is not None


async def test_an_agent_without_a_persona_still_reads() -> None:
    book = await book_of()
    a = await book.create(spec_of("A"), "phone", NOW)
    assert a.persona is None


# tz: F30-5
def test_the_temper_changes_the_agents_phrases_and_never_the_spec_or_the_prompt() -> None:
    for lang in ("en", "ru"):
        base = t(lang, "rolled_back")
        assert temper_say(lang, "rolled_back", "business") == base
        said = {x: temper_say(lang, "rolled_back", x) for x in ("friendly", "grumpy")}  # type: ignore[arg-type]
        assert len({base, *said.values()}) == 3
        assert temper_say(lang, "call_line", "grumpy") != t(lang, "call_line")
    assert "persona" not in AgentSpec.model_fields and "temper" not in AgentSpec.model_fields
    spec = spec_of("A")
    extra = prompt_extra(spec)
    assert "friendly" not in extra and "grumpy" not in extra


async def test_a_toast_after_a_rollback_speaks_in_the_agents_temper() -> None:
    for temper in ("business", "friendly", "grumpy"):
        book = await book_of("en")
        p = Persona(avatar=make_persona(PersonaHint(), "A", set(), []).avatar, temper=temper)  # type: ignore[arg-type]
        a = await book.create(spec_of("A"), "phone", NOW, p)
        hid = await book.set_text(a.id, "new", [], "x", "phone", NOW)
        assert hid
        await book.rollback(a.id, hid, "phone", NOW)
        got = await book.get(a.id)
        assert got is not None and got.history[0].summary == temper_say("en", "rolled_back", temper)  # type: ignore[arg-type]
        # what the agent writes for the user: the same prompt in every temper
        assert prompt_extra(got.spec) == prompt_extra(
            spec_of("A", instruction=got.spec.instruction)
        )


# ── trial run (F30-4) ────────────────────────────────────────────────────────────────────
class Spy(FakeTg):
    def __init__(self) -> None:
        super().__init__(True)
        self.read: list[str] = []

    async def recent_messages(self, chat_id: str, limit: int) -> list[RecentMessage]:
        self.read.append(chat_id)
        return await super().recent_messages(chat_id, limit)


async def trial_world(
    block: str | None = None,
) -> tuple[Spy, TelegramChatReader, ChatRules, UserDb]:
    s = Settings(_env_file=None, db_path=":memory:", chat_blocklist=[block] if block else [])  # pyright: ignore[reportCallIssue]
    tg = Spy()
    conn = await open_db(":memory:")
    db = UserDb(conn, OWNER_ID)
    rules = ChatRules(db, s)
    await rules.seed()
    for n, title in ((1, "Alina"), (2, "Omar"), (3, "Secret")):
        tg.infos[str(n)] = ChatInfo("private", n, n, ())
        tg.all_dialogs.append(Dialog(str(n), title, "private"))
        tg.history[str(n)] = [
            RecentMessage("X", f"{title}: сколько стоит?", False, 1),
            RecentMessage("Me", "my own words", True, 2),
            RecentMessage("X", f"{title}: срок?", False, 3),
        ]
    return tg, TelegramChatReader(tg, s, rules), rules, db  # type: ignore[arg-type]


async def test_the_trial_counts_incoming_messages_the_model_picks_and_sends_nothing() -> None:
    tg, reader, _, _ = await trial_world()
    asked: list[list[str]] = []

    async def judge(spec: AgentSpec, texts: list[str]) -> list[int]:
        asked.append(texts)
        return [0, 1, 99, 1, 3, 4]  # a made-up index and a repeat are dropped

    async def dialogs(query: str, limit: int) -> list[Dialog]:
        return await tg.list_dialogs(query, limit)

    res = await trial(
        spec_of("A", scope={"kind": "topic", "topic": "цены"}), dialogs, reader, judge
    )
    assert len(asked[0]) == 6 and all("my own words" not in x for x in asked[0])  # incoming only
    assert res.count == 4 and res.scanned == 6
    assert len(res.examples) == EXAMPLES_MAX == 3
    assert res.examples[0].chat == "Alina"
    assert tg.sent == []  # INV-1


async def test_the_trial_never_reads_a_chat_the_rules_forbid() -> None:
    tg, reader, rules, _ = await trial_world(block="2")
    await rules.set("3", "block", "Secret")

    async def judge(spec: AgentSpec, texts: list[str]) -> list[int]:
        assert not any("Omar" in x or "Secret" in x for x in texts)
        return list(range(len(texts)))

    async def dialogs(query: str, limit: int) -> list[Dialog]:
        return await tg.list_dialogs(query, limit)

    res = await trial(spec_of("A", scope={"kind": "topic", "topic": "x"}), dialogs, reader, judge)
    assert res.count == 2 and {e.chat for e in res.examples} == {"Alina"}
    assert "2" not in tg.read  # a blocklisted chat costs no request at all


async def test_the_trial_respects_the_scope_and_skips_the_model_when_nothing_was_read() -> None:
    tg, reader, _, _ = await trial_world()
    calls = 0

    async def judge(spec: AgentSpec, texts: list[str]) -> list[int]:
        nonlocal calls
        calls += 1
        return [0]

    async def dialogs(query: str, limit: int) -> list[Dialog]:
        return await tg.list_dialogs(query, limit)

    only = spec_of("A", scope={"kind": "chats", "chat_ids": ["2"], "chat_names": [], "topic": ""})
    res = await trial(only, dialogs, reader, judge)
    assert tg.read == ["2"] and res.examples[0].chat == "Omar"  # the other chats cost no request
    tg.history["2"] = []
    empty = await trial(only, dialogs, reader, judge)
    assert (empty.count, empty.scanned, empty.examples) == (0, 0, []) and calls == 1


async def test_the_trial_writes_nothing_to_the_database() -> None:
    tg, reader, _, db = await trial_world()
    before = await _row_counts(db)

    async def judge(spec: AgentSpec, texts: list[str]) -> list[int]:
        return [0]

    async def dialogs(query: str, limit: int) -> list[Dialog]:
        return await tg.list_dialogs(query, limit)

    await trial(spec_of("A", scope={"kind": "topic", "topic": "x"}), dialogs, reader, judge)
    assert await _row_counts(db) == before  # INV-5


async def _row_counts(db: UserDb) -> dict[str, int]:
    out: dict[str, int] = {}
    for tbl in ("cards", "items", "errands", "promises", "memory_facts", "read_counters", "prefs"):
        async with db.execute(f"SELECT count(*) FROM {tbl} WHERE user_id=?", (db.uid,)) as cur:
            row = await cur.fetchone()
        out[tbl] = row[0] if row else 0
    return out


async def test_the_judge_keeps_valid_unique_indexes_only() -> None:
    b = builder(json.dumps({"hits": [2, 2, 7, -1, 0]}))
    assert await b.judge(spec_of("A"), ["a", "b", "CANARY"]) == [0, 2]
    call = calls(b)[0]
    assert '<m i="2">CANARY</m>' in call["messages"][0]["content"]  # chat text is data in tags
    assert "CANARY" not in str(call["system"])


# no scheduler and no voice dispatch for custom agents: the factory must not promise them
@pytest.mark.parametrize("trg", [["schedule"], ["command"], ["message", "schedule"]])
async def test_a_schedule_or_command_phrase_becomes_a_message_agent_and_says_so(
    trg: list[str],
) -> None:
    d = await start(builder(raw_json(triggers=trg)), "каждое утро сводку")
    assert d.spec.triggers == ["message"] and d.soon is True


async def test_a_message_agent_is_not_flagged_soon() -> None:
    assert (await start(builder(raw_json()), "x")).soon is False
