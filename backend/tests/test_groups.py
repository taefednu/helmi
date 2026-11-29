"""F28: cheap group filter, size gate, digest cadence, digest line, reply to the source message."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from nod.groups import (
    DigestBuffer,
    GroupMessage,
    Me,
    build_prompt,
    classify,
    digest_line,
    group_reply,
    should_process_group,
)

DATA = json.loads((Path(__file__).parent / "fixtures" / "groups_20.json").read_text())
ME_RAW: dict[str, Any] = DATA["me"]
ME = Me(ME_RAW["user_id"], ME_RAW["username"], tuple(ME_RAW["names"]))
WATCH: list[str] = DATA["agent_watch"]
CHAT: dict[str, str] = DATA["chat"]


def _msgs() -> list[tuple[GroupMessage, str]]:
    out: list[tuple[GroupMessage, str]] = []
    for m in cast("list[dict[str, Any]]", DATA["messages"]):
        out.append(
            (
                GroupMessage(
                    chat_id=CHAT["chat_id"],
                    msg_id=m["msg_id"],
                    sender_id=m["sender_id"],
                    sender_name=m["sender_name"],
                    text=m["text"],
                    date=datetime.fromisoformat(m["date"]),
                    reply_to_sender_id=m.get("reply_to_sender_id"),
                    mentions=tuple(m.get("mentions", ())),
                ),
                m["expect"],
            )
        )
    return out


def test_exactly_8_cards_and_expected_kinds() -> None:
    kinds = [(classify(m, ME, WATCH), exp, m.msg_id) for m, exp in _msgs()]
    assert [k for k, e, _ in kinds if k != e] == []
    assert sum(k == "card" for k, _, _ in kinds) == 8


def test_filter_cuts_70_percent_of_background_without_ai() -> None:
    bg = [m for m, exp in _msgs() if exp != "card"]
    assert len(bg) == 12
    assert sum(classify(m, ME, WATCH) != "card" for m in bg) / len(bg) >= 0.7


def test_name_without_question_is_not_a_card() -> None:
    m = next(x for x, _ in _msgs() if x.msg_id == 8)
    assert classify(m, ME, WATCH) == "digest"
    assert classify(m, ME, ["вчера"]) == "card"  # the agent's task still wins


def test_group_over_200_needs_explicit_choice() -> None:
    assert should_process_group(200, False)
    assert not should_process_group(201, False)
    assert should_process_group(5000, True)


def test_digest_not_more_often_than_interval() -> None:
    buf = DigestBuffer(timedelta(hours=2))
    t0 = datetime(2026, 11, 27, 9, 0)
    for m, _ in _msgs():
        buf.add(m, classify(m, ME, WATCH), CHAT["title"])
    assert buf.due(t0 + timedelta(minutes=59)) == []  # window opened 09:00
    assert buf.due(t0 + timedelta(hours=2)) == [CHAT["chat_id"]]
    batch = buf.take(CHAT["chat_id"])
    assert batch is not None
    assert (batch.count, batch.waiting) == (10, 8)
    assert len(batch.excerpts) <= 6
    # new message right after: next digest is a full interval later, not at once
    m, _ = _msgs()[0]
    later = replace(m, date=t0 + timedelta(hours=2, minutes=1))
    buf.add(later, "digest", CHAT["title"])
    assert buf.due(t0 + timedelta(hours=3)) == []
    assert buf.due(t0 + timedelta(hours=4, minutes=2)) == [CHAT["chat_id"]]


def test_prompt_and_digest_line_ru_en() -> None:
    buf = DigestBuffer()
    for m, _ in _msgs():
        buf.add(m, classify(m, ME, WATCH), CHAT["title"])
    batch = buf.take(CHAT["chat_id"])
    assert batch is not None
    p = build_prompt(batch, "ru")
    assert "Russian" in p and "Команда" in p and "8 messages" in p
    assert digest_line("Команда", "решили сдвинуть релиз.", 2, "ru") == (
        "Команда: решили сдвинуть релиз. Тебя ждут: 2"
    )
    assert (
        digest_line("Team", "release moved.", 2, "en") == "Team: release moved. Waiting for you: 2"
    )
    assert "ждут" not in digest_line("Команда", "всё тихо.", 0, "ru")


def test_reply_carries_source_message_id() -> None:
    src = next(m for m, _ in _msgs() if m.msg_id == 6)
    r = group_reply(src, "Успею", CHAT["title"])
    assert r.reply_to_msg_id == 6
    act = r.as_action()
    assert act["reply_to"] == 6 and act["chat_id"] == CHAT["chat_id"]
    assert r.receipt_target() == {"group": "Команда", "reply_to_msg_id": 6}


# tz: F28 (the profile name is «Илианчик Петров 🥐», people write «Илиан,»)
def test_profile_name_with_emoji_and_suffix_matches_the_short_name() -> None:
    me = Me("1", None, ("Илианчик Петров 🥐",))

    def msg(t: str) -> GroupMessage:
        return GroupMessage("-1", 1, "2", "Кристина", t, datetime(2026, 11, 29, tzinfo=UTC))

    assert classify(msg("Илиан, ты завтра сможешь созвониться?"), me) == "card"
    assert classify(msg(" илиан, ты завтра сможешь?"), me) == "card"
    assert classify(msg("Или ты завтра сможешь?"), me) == "digest"  # 'или' is 3 letters
    assert classify(msg("Ватрушка, сможешь?"), me) == "digest"  # not a prefix either way


# tz: F28 (the profile is in Latin, people write in Cyrillic)
def test_latin_profile_name_meets_cyrillic_text() -> None:
    me = Me("1", None, ("Ilian",))

    def kind(t: str) -> str:
        return classify(GroupMessage("-1", 1, "2", "K", t, datetime(2026, 11, 29, tzinfo=UTC)), me)

    assert kind("илиан, ты завтра сможешь?") == "card"
    assert kind("Илианчик, ты завтра сможешь?") == "card"
    assert kind("Или, ты завтра сможешь?") == "digest"
    assert kind("всем привет") == "digest"
    me = Me("1", "taefednu", ())
    assert kind("Taefednu, сможешь?") == "card"
