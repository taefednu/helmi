import logging
from datetime import UTC, datetime
from typing import Any, get_args

import pytest

from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.executor import Ports, execute
from nod.schemas import Card, CardStatus
from nod.settings import Settings

SECRET = "SECRET-BODY-42"
REPLY: dict[str, Any] = {
    "kind": "tg.send_message",
    "chat_id": "1",
    "chat_title": "Amal",
    "text": SECRET,
    "reply_to": 7,
}
EVENT: dict[str, Any] = {
    "kind": "cal.create_event",
    "title": "Sync",
    "start": datetime(2026, 11, 26, 10, 0, tzinfo=UTC),  # Thu 15:00 Tashkent
    "end": datetime(2026, 11, 26, 11, 0, tzinfo=UTC),
}


def make(actions: list[dict[str, Any]], status: str = "approved") -> Card:
    return Card.model_validate(
        {
            "id": "01C",
            "version": 1,
            "status": status,
            "created_at": datetime(2026, 11, 25, tzinfo=UTC),
            "source": "incoming",
            "from": "Amal",
            "gist": "g",
            "proposal": "p",
            "preview": "v",
            "actions": actions,
        }
    )


def ports(**kw: Any) -> tuple[Ports, FakeTelegram, FakeCalendar]:
    tg, cal = FakeTelegram(**kw), FakeCalendar()
    return Ports(tg, cal), tg, cal


def sent(tg: FakeTelegram) -> list[str]:
    return [c[0] for c in tg.calls if c[0].startswith("send")]


# tz: INV-2
@pytest.mark.parametrize("status", [s for s in get_args(CardStatus) if s != "approved"])
async def test_not_approved_sends_nothing(status: str) -> None:
    p, tg, cal = ports()
    r = await execute(make([REPLY, EVENT], status), p)
    assert not r.ok and r.error == "Not approved"
    assert tg.calls == [] and cal.calls == []


async def test_reply_and_event_in_order() -> None:
    p, tg, cal = ports()
    r = await execute(make([REPLY, EVENT]), p)
    assert r.ok and r.summary == ["Sent to Amal", "Event: Thu 15:00"]
    assert sent(tg) == ["send_message"]
    assert tg.calls[-1] == ("send_message", ("1", SECRET, 7))
    assert [c[0] for c in cal.calls] == ["create_event"]


async def test_failure_on_second_action_no_retry() -> None:
    p, tg, cal = ports()
    cal.fail_on = {"create_event"}
    r = await execute(make([REPLY, EVENT]), p)
    assert not r.ok and r.partial == ["tg.send_message"]
    assert r.error == "Sent part; calendar failed"
    assert sent(tg) == ["send_message"] and len(cal.calls) == 1


async def test_chat_not_allowed_fails_before_send() -> None:
    p, tg, cal = ports(allowed=False)
    r = await execute(make([EVENT, REPLY]), p)
    assert not r.ok and r.error == "Chat not allowed" and r.partial == []
    assert sent(tg) == [] and cal.calls == []  # the event BEFORE the denied chat is not made either


async def test_chat_check_failure_fails_closed() -> None:
    p, tg, cal = ports(fail_on={"is_chat_allowed"})  # e.g. Telegram not connected
    r = await execute(make([EVENT, REPLY]), p)
    assert not r.ok and r.error == "Telegram unavailable" and r.partial == []
    assert sent(tg) == [] and cal.calls == []


async def test_reminder_not_supported() -> None:
    p, _, _ = ports()
    r = await execute(make([{"kind": "reminder.create", "text": "x", "at": EVENT["start"]}]), p)
    assert not r.ok and r.error == "Not supported"


async def test_logs_have_no_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    p, _, _ = ports(fail_on={"send_message"})
    await execute(make([REPLY]), p)  # failure path, exception message must not leak either
    p2, _, _ = ports()
    await execute(make([REPLY, EVENT]), p2)
    assert caplog.records and SECRET not in caplog.text and "Amal" not in caplog.text


async def test_summary_grapheme_budget() -> None:
    title = "👨‍👩‍👧‍👦" * 40
    p, _, _ = ports()
    r = await execute(make([{**REPLY, "chat_title": title}]), p)
    line = r.summary[0]
    assert line.endswith("…") and line == "Sent to " + "👨‍👩‍👧‍👦" * 23 + "…"  # 8 + 23 + 1 = 32


async def test_policy_checked_for_all_chats_before_first_send() -> None:
    p, tg, _ = ports(allowed={"1"})  # chat 1 allowed, chat 2 denied
    r = await execute(make([REPLY, {**REPLY, "chat_id": "2"}]), p)
    assert not r.ok and r.error == "Chat not allowed" and sent(tg) == []


async def test_send_timeout_is_not_retryable() -> None:
    class Slow(FakeTelegram):
        async def send_message(self, *a: Any, **k: Any) -> int:
            raise TimeoutError

    tg = Slow()
    r = await execute(make([REPLY]), Ports(tg, FakeCalendar()))
    assert not r.ok and not r.retry and r.error == "Not sure it reached Amal. Check Telegram."
    long = REPLY | {"chat_title": "A" * 40}  # the name is cut to 24, the phrase fits 80
    r = await execute(make([long]), Ports(tg, FakeCalendar()))
    assert len(r.error) <= 80 and "A" * 23 + "…" in r.error
    p, _, _ = ports(fail_on={"send_message"})  # other network errors stay retryable
    assert (await execute(make([REPLY]), p)).retry


async def test_event_key_is_stable_per_card_and_action_index() -> None:
    p, _tg, cal = ports()
    card = make([REPLY, EVENT])
    await execute(card, p)
    await execute(card, p)  # a retry of the same card
    assert cal.event_keys[0] == cal.event_keys[1] == f"{card.id}:1"  # type: ignore[attr-defined]


async def test_summary_language_and_time_zone_come_from_the_given_settings() -> None:
    """A second user reads English while the global setting is Russian, and the other way round."""

    def cfg(lang: str, tz: str) -> Settings:
        return Settings(_env_file=None, ui_lang=lang, timezone=tz)  # type: ignore[call-arg]  # pyright: ignore

    for lang, word in (("en", "Sent to"), ("ru", "Отправлено")):
        p, _, _ = ports()
        r = await execute(make([REPLY]), p, settings=cfg(lang, "UTC"))
        assert r.ok and r.summary[0].startswith(word)
    p, _, _ = ports()
    r = await execute(make([EVENT]), p, settings=cfg("en", "UTC"))
    assert r.summary[0] == "Event: Thu 10:00"  # UTC, not the global Tashkent
