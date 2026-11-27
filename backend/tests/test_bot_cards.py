# ruff: noqa: RUF001  # Cyrillic strings of the bot
"""F26a: bot card rendering, callback signing (INV-10c), message splitting (INV-8)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from nod import bot_cards as bc
from nod.schemas import Card, Receipt

S, U = "secret", 42
ULID = "01JABCDEFGHJKMNPQRSTVWXYZ0"


def _card(preview: str = "Ok, see you at 5", cid: str = ULID) -> Card:
    return Card.model_validate(
        {
            "id": cid, "version": 1, "status": "pending",
            "created_at": datetime(2026, 11, 27, tzinfo=UTC), "source": "incoming",
            "from": "Anya", "gist": "asks about five", "proposal": "Reply",
            "preview": preview, "actions": [],
        }
    )  # fmt: skip


def _buttons(markup: bc.Markup) -> list[dict[str, str]]:
    return [b for row in markup["inline_keyboard"] for b in row]


@pytest.mark.parametrize(("lang", "send", "stop"), [
    ("en", "Send", "Stop reading this chat"),
    ("ru", "Отправить", "Больше не читать этот чат"),
])  # fmt: skip
def test_render_card_languages(lang: bc.Lang, send: str, stop: str) -> None:
    [(text, kb)] = bc.render_card(_card(), lang, S, U)
    assert text == "Anya: asks about five\n\nOk, see you at 5"
    assert kb is not None
    labels = [b["text"] for b in _buttons(kb)]
    assert labels[0] == send
    assert labels[-1] == stop
    assert [b["callback_data"].split(":")[0] for b in _buttons(kb)] == [
        "send", "edit", "skip", "stop",
    ]  # fmt: skip


def test_long_reply_split_without_loss() -> None:
    reply = ("word " * 150 + "\n") * 5 + "😀" * 170  # 4090 units: with the header over the limit
    parts = bc.render_card(_card(reply), "en", S, U)
    assert len(parts) > 1
    assert "".join(t for t, _ in parts) == f"Anya: asks about five\n\n{reply}"
    assert all(bc.utf16_len(t) <= bc.TEXT_LIMIT for t, _ in parts)
    assert [m is None for _, m in parts] == [True] * (len(parts) - 1) + [False]


def test_callback_roundtrip_and_refusals() -> None:
    data = bc.callback_data(S, U, ULID, 1, "send")
    cb = bc.parse_and_verify(S, data, U, U)
    assert cb is not None
    assert (cb.action, cb.card) == ("send", ULID)
    assert bc.parse_and_verify(S, data, 7, U) is None  # foreign from.id
    assert bc.parse_and_verify(S, data, None, U) is None
    assert bc.parse_and_verify("other", data, U, U) is None  # foreign secret
    assert bc.parse_and_verify(S, data.replace("send", "skip", 1), U, U) is None  # action swapped
    other = bc.callback_data(S, U, "01JZZZZZZZZZZZZZZZZZZZZZZZ", 1, "send")
    replay = f"send:{ULID}:{other.rsplit(':', 1)[1]}"  # old sig, another card
    assert bc.parse_and_verify(S, replay, U, U) is None
    assert (
        bc.parse_and_verify(S, bc.callback_data(S, 7, ULID, 1, "send"), U, U) is None
    )  # sig of another user
    for bad in ("", "send", "send:x", "nuke:a:b", "send::" + "0" * 16, "a:b:c:d"):
        assert bc.parse_and_verify(S, bad, U, U) is None


def test_callback_data_fits_64_bytes_with_long_ids() -> None:
    for cid in (ULID, "x" * 200, "ы" * 40):
        kb = bc.card_keyboard(S, U, cid, 1, "ru")
        for b in _buttons(kb):
            assert len(b["callback_data"].encode()) <= bc.DATA_LIMIT
        data = _buttons(kb)[0]["callback_data"]
        cb = bc.parse_and_verify(S, data, U, U)
        assert cb is not None
        assert cb.card == bc.card_ref(cid)
    assert bc.card_ref(ULID) == ULID
    assert bc.card_ref("x" * 200) != bc.card_ref("x" * 199)


def test_undo_and_receipt() -> None:
    text, kb = bc.undo_message(3, "ru", S, U, ULID, 1)
    assert text == "Отправлю через 3…"
    [btn] = _buttons(kb)
    assert btn["text"] == "Отменить (3)"
    cb = bc.parse_and_verify(S, btn["callback_data"], U, U)
    assert cb is not None
    assert cb.action == "undo"
    r = Receipt(id="r", card_id=ULID, kind="tg.message", target="Anya",
                at=datetime(2026, 11, 27, 9, 5, tzinfo=UTC), text="Ok", ref="1")  # fmt: skip
    assert bc.receipt_message(r, "en", "UTC") == "Sent to Anya at 09:05:\n\nOk"
    # the user's local time, not UTC
    assert bc.receipt_message(r, "en", "Asia/Tashkent").startswith("Sent to Anya at 14:05:")


UPDATE: dict[str, Any] = {
    "update_id": 9,
    "callback_query": {
        "id": "777", "from": {"id": U, "is_bot": False}, "data": "",
        "message": {"message_id": 55, "chat": {"id": U, "type": "private"}},
    },
}  # fmt: skip


def test_parse_update() -> None:
    good = {**UPDATE, "callback_query": {**UPDATE["callback_query"],
            "data": bc.callback_data(S, U, ULID, 1, "edit")}}  # fmt: skip
    cb = bc.parse_update(good, S, U)
    assert cb == bc.Callback("edit", ULID, "777", U, 55, 1)
    assert bc.parse_update(good, S, 1) is None
    assert bc.parse_update(UPDATE, S, U) is None  # empty data
    assert bc.parse_update({"update_id": 1, "message": {}}, S, U) is None
    assert bc.callback_query_id(UPDATE) == "777"
    assert bc.callback_query_id({"message": {}}) is None


class _Fake:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def _call(
        self, method: str, body: dict[str, Any], wait_s: float | None = None, retry: bool = True
    ) -> Any:
        self.calls.append((method, body))
        return {"message_id": len(self.calls)}


async def test_client_calls() -> None:
    bot = _Fake()
    ids = await bc.send_card(bot, 5, _card("a" * 4090), "en", S, U)
    assert ids == [1, 2]
    assert "reply_markup" not in bot.calls[0][1]
    assert "reply_markup" in bot.calls[1][1]
    assert await bc.edit_text(bot, 5, 2, "x")
    assert "reply_markup" not in bot.calls[2][1]
    assert await bc.refuse(bot, "777", "en")
    assert bot.calls[3] == (
        "answerCallbackQuery",
        {"callback_query_id": "777", "show_alert": True, "text": "This button does not work"},
    )
    assert all("parse_mode" not in b for _, b in bot.calls)


# tz: F33 (review 27.11: the bot card showed no translation)
@pytest.mark.parametrize(
    ("lang", "marks"),
    [
        ("en", ["Translated from Uzbek:", "Translation of the reply (not sent):"]),
        ("ru", ["Перевод с узбекского:", "Перевод ответа (не отправится):"]),
    ],
)
def test_render_card_shows_both_translations_and_the_reply_stays_whole(
    lang: bc.Lang, marks: list[str]
) -> None:
    card = _card("Ha, juma kuni.").model_copy(
        update={"thread_lang": "uz", "translation": "Hello, Friday?", "reply_translation": "Yes."}
    )
    [(text, kb)] = bc.render_card(card, lang, S, U)
    assert kb is not None
    head, incoming, rest = text.partition(f"{marks[0]}\nHello, Friday?\n\n")
    assert head == "Anya: asks about five\n\n" and incoming
    assert rest == f"Ha, juma kuni.\n\n{marks[1]}\nYes."  # the reply as it is sent, then its twin


def test_render_card_without_translation_is_unchanged() -> None:
    [(text, _)] = bc.render_card(_card(), "en", S, U)
    assert "Translat" not in text and text.endswith("Ok, see you at 5")
