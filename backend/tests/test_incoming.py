"""Card.incoming: raw text of the series, memory + WS only (INV-5)."""

from collections.abc import Callable

from tests import test_series
from tests.test_live import FakeStt, msg
from tests.test_series import Series

make_series = test_series.make_series  # the fixture, shared


def test_card_carries_series_text_joined_by_newline(make_series: Callable[..., Series]) -> None:
    env = make_series(FakeStt("voice words"))
    env.deliver(msg(msg_id=1, text="first line"))
    env.deliver(msg(msg_id=2, text="", voice_seconds=4))
    env.deliver(msg(msg_id=3, text="caption", photo=True))
    env.clock.t += env.ingest.hub.settings.series_silence_seconds
    env.close()
    (card,) = env.queue()
    assert card["incoming"] == "first line\nvoice words\ncaption"


def test_incoming_is_absent_once_memory_is_gone(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.deliver(msg(msg_id=1, text="hello"))
    env.clock.t += env.ingest.hub.settings.series_silence_seconds
    env.close()
    env.ingest._parts.clear()  # pyright: ignore[reportPrivateUsage]  # as after a restart
    (card,) = env.queue()
    assert "incoming" not in card


def test_card_has_voice_only_when_series_had_a_voice(make_series: Callable[..., Series]) -> None:
    env = make_series(FakeStt("voice words"))
    env.deliver(msg(msg_id=1, text="", voice_seconds=4))
    env.clock.t += env.ingest.hub.settings.series_silence_seconds
    env.close()
    (card,) = env.queue()
    assert card["has_voice"] is True
    env2 = make_series()
    env2.deliver(msg(msg_id=1, text="hello"))
    env2.clock.t += env2.ingest.hub.settings.series_silence_seconds
    env2.close()
    (plain,) = env2.queue()
    assert "has_voice" not in plain


def test_photo_without_caption_has_no_incoming(make_series: Callable[..., Series]) -> None:
    env = make_series()
    env.deliver(msg(msg_id=1, text="", photo=True))
    env.clock.t += env.ingest.hub.settings.series_silence_seconds
    env.close()
    (card,) = env.queue()
    assert "incoming" not in card
