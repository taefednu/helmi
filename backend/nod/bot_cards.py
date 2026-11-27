"""F26a: approval card as a Telegram bot message (mode without glasses). Pure functions plus thin
calls over ``Bot._call``; nothing here writes to the outside world on its own: a verified callback
only tells the caller what the user pressed, the send goes through the executor (INV-4).

Reply text goes out without parse_mode, byte for byte (INV-8). ``callback_data`` is
``{action}:{card_ref}:{version}:{sig}``; ``sig`` = first 16 hex of HMAC-SHA256(secret,
``user|card|version|action``), so a button approves the version it was drawn with (INV-8)
(INV-10c). ``card_ref`` is the card id, or ``~`` + 20 hex of its sha256 when the id would not fit
the 64-byte limit: the caller maps it back with ``card_ref(card.id) == cb.card``.
"""

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any, Literal, Protocol, cast
from zoneinfo import ZoneInfo

from nod.schemas import Card, Receipt, utf16_len

Lang = Literal["en", "ru"]
Markup = dict[str, Any]
ACTIONS = ("send", "edit", "skip", "stop", "undo")
TEXT_LIMIT = 4096  # Telegram, in UTF-16 units
DATA_LIMIT = 64  # callback_data, bytes
SIG_LEN = 16
_REF_HASH = 20
_VERSION_ROOM = len("999999:")  # a card is rewritten a handful of times, never a million

_T = {
    "en": {
        "send": "Send",
        "edit": "Edit",
        "skip": "Skip",
        "stop": "Stop reading this chat",
        "undo": "Undo ({n})",
        "undoing": "Sending in {n}…",
        "sent": "Sent to {target} at {time}:\n\n{text}",
        "edit_prompt": "Send the new text or a voice message.",
        "refused": "This button does not work",
        "undone": "Undone. Nothing was sent.",
        "stale": "This card is already handled.",
        "changed": "The card changed. Here is the new one.",
        "failed": "Not sent: something went wrong.",
        "stop_soon": "Not available yet.",
        "too_long": "Too long for Telegram. Send a shorter text.",
        "no_voice": "Could not read the voice message. Send text instead.",
        "tr_in": "Translated from {lang}:",
        "tr_out": "Translation of the reply (not sent):",
        "lang_ru": "Russian",
        "lang_en": "English",
        "lang_uz": "Uzbek",
    },
    "ru": {
        "send": "Отправить",
        "edit": "Изменить",
        "skip": "Пропустить",
        "stop": "Больше не читать этот чат",
        "undo": "Отменить ({n})",
        "undoing": "Отправлю через {n}…",
        "sent": "Отправлено: {target}, {time}:\n\n{text}",
        "edit_prompt": "Пришли новый текст или голосовое.",
        "refused": "Эта кнопка не работает",
        "undone": "Отменено. Ничего не ушло.",
        "stale": "Эта карточка уже обработана.",
        "changed": "Карточка изменилась. Вот новая.",
        "failed": "Отправка не удалась: что-то пошло не так.",
        "stop_soon": "Пока недоступно.",
        "too_long": "Слишком длинно для Telegram. Пришли текст короче.",
        "no_voice": "Голосовое разобрать не вышло. Пришли текстом.",
        "tr_in": "Перевод с {lang}:",  # noqa: RUF001
        "tr_out": "Перевод ответа (не отправится):",
        "lang_ru": "русского",
        "lang_en": "английского",
        "lang_uz": "узбекского",
    },
}


@dataclass(frozen=True)
class Callback:
    action: str
    card: str  # card_ref
    query_id: str | None = None
    chat_id: int | None = None
    message_id: int | None = None
    version: int = 0  # the card version the button was drawn with


def card_ref(card_id: str) -> str:
    room = len(f"{max(ACTIONS, key=len)}:{card_id}:".encode()) + _VERSION_ROOM + SIG_LEN
    fits = room <= DATA_LIMIT
    return card_id if fits else "~" + hashlib.sha256(card_id.encode()).hexdigest()[:_REF_HASH]


def sign(secret: str, user_id: int, card_id: str, version: int, action: str) -> str:
    msg = f"{user_id}|{card_id}|{version}|{action}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()[:SIG_LEN]


def callback_data(secret: str, user_id: int, card_id: str, version: int, action: str) -> str:
    ref = card_ref(card_id)
    return f"{action}:{ref}:{version}:{sign(secret, user_id, ref, version, action)}"


def parse_and_verify(
    secret: str, data: str, from_user_id: int | None, expected_user_id: int
) -> Callback | None:
    """None: foreign user, bad or foreign signature, malformed string, unknown action."""
    if from_user_id is None or from_user_id != expected_user_id:
        return None
    parts = data.split(":")
    if len(parts) != 4 or parts[0] not in ACTIONS or not parts[1] or not parts[2].isdecimal():
        return None
    action, ref, ver, sig = parts
    good = sign(secret, expected_user_id, ref, int(ver), action)
    if not hmac.compare_digest(sig.encode(), good.encode()):
        return None
    return Callback(action, ref, version=int(ver))


def _button(lang: Lang, key: str, data: str, **fmt: Any) -> dict[str, str]:
    return {"text": _T[lang][key].format(**fmt), "callback_data": data}


def _chunks(text: str) -> list[str]:
    """Pieces of at most TEXT_LIMIT UTF-16 units; ''.join(pieces) == text (cut after a newline or
    a space when there is one)."""
    out: list[str] = []
    while utf16_len(text) > TEXT_LIMIT:
        cut, units = 0, 0
        for i, ch in enumerate(text):
            units += 2 if ord(ch) > 0xFFFF else 1
            if units > TEXT_LIMIT:
                break
            cut = i + 1
        head = text[:cut]
        soft = max(head.rfind("\n"), head.rfind(" "))
        cut = soft + 1 if soft > 0 else cut
        out.append(text[:cut])
        text = text[cut:]
    return [*out, text]


def card_keyboard(secret: str, user_id: int, card_id: str, version: int, lang: Lang) -> Markup:
    def b(a: str) -> dict[str, str]:
        return _button(lang, a, callback_data(secret, user_id, card_id, version, a))

    return {"inline_keyboard": [[b("send"), b("edit")], [b("skip")], [b("stop")]]}


def render_card(
    card: Card, lang: Lang, secret: str, user_id: int
) -> list[tuple[str, Markup | None]]:
    """[(text, markup)]: who, gist, (F33: the incoming translation), the whole reply, (the reply
    translation, marked as not sent); buttons only on the last part. No parse_mode anywhere."""
    x = _T[lang]
    tr_in = tr_out = ""
    if card.translation:
        name = x.get(f"lang_{card.thread_lang}", card.thread_lang or "")
        tr_in = f"{x['tr_in'].format(lang=name)}\n{card.translation}\n\n"
    if card.reply_translation:
        tr_out = f"\n\n{x['tr_out']}\n{card.reply_translation}"
    parts = _chunks(f"{card.from_}: {card.gist}\n\n{tr_in}{card.preview}{tr_out}")
    kb = card_keyboard(secret, user_id, card.id, card.version, lang)
    return [(p, kb if i == len(parts) - 1 else None) for i, p in enumerate(parts)]


def undo_message(
    seconds_left: int, lang: Lang, secret: str, user_id: int, card_id: str, version: int
) -> tuple[str, Markup]:
    text = _T[lang]["undoing"].format(n=seconds_left)
    data = callback_data(secret, user_id, card_id, version, "undo")
    btn = _button(lang, "undo", data, n=seconds_left)
    return text, {"inline_keyboard": [[btn]]}


def receipt_message(receipt: Receipt, lang: Lang, tz: str) -> str:
    return _T[lang]["sent"].format(
        target=receipt.target,
        time=receipt.at.astimezone(ZoneInfo(tz)).strftime("%H:%M"),
        text=receipt.text,
    )


def say(lang: Lang, key: str) -> str:
    return _T[lang][key]


def edit_prompt(lang: Lang) -> str:
    return _T[lang]["edit_prompt"]


# ── client over Bot._call ────────────────────────────────────────────────────
class Caller(Protocol):
    async def _call(
        self, method: str, body: dict[str, Any], wait_s: float | None = None, retry: bool = True
    ) -> Any: ...


async def send_text(
    bot: Caller, chat_id: int, text: str, markup: Markup | None = None
) -> int | None:
    body: dict[str, Any] = {"chat_id": chat_id, "text": text}
    if markup:
        body["reply_markup"] = markup
    res = await bot._call("sendMessage", body)  # pyright: ignore[reportPrivateUsage]
    return int(res["message_id"]) if res else None


async def edit_text(
    bot: Caller, chat_id: int, message_id: int, text: str, markup: Markup | None = None
) -> bool:
    body: dict[str, Any] = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if markup:
        body["reply_markup"] = markup  # no markup: Telegram drops the old buttons
    return await bot._call("editMessageText", body) is not None  # pyright: ignore[reportPrivateUsage]


async def clear_buttons(bot: Caller, chat_id: int, message_id: int) -> bool:
    body: dict[str, Any] = {
        "chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []},
    }  # fmt: skip
    return await bot._call("editMessageReplyMarkup", body) is not None  # pyright: ignore[reportPrivateUsage]


async def send_card(
    bot: Caller, chat_id: int, card: Card, lang: Lang, secret: str, user_id: int
) -> list[int]:
    ids: list[int] = []
    for text, markup in render_card(card, lang, secret, user_id):
        if (mid := await send_text(bot, chat_id, text, markup)) is not None:
            ids.append(mid)
    return ids


async def answer(bot: Caller, query_id: str, text: str | None = None, alert: bool = False) -> bool:
    body: dict[str, Any] = {"callback_query_id": query_id, "show_alert": alert}
    if text:
        body["text"] = text
    return await bot._call("answerCallbackQuery", body) is not None  # pyright: ignore[reportPrivateUsage]


async def refuse(bot: Caller, query_id: str, lang: Lang) -> bool:
    return await answer(bot, query_id, _T[lang]["refused"], alert=True)


def _d(x: object) -> dict[str, Any]:
    return cast("dict[str, Any]", x) if isinstance(x, dict) else {}


def callback_query_id(update: dict[str, Any]) -> str | None:
    q = _d(update.get("callback_query"))
    return str(q["id"]) if "id" in q else None


def parse_update(update: dict[str, Any], secret: str, expected_user_id: int) -> Callback | None:
    """A verified Callback from a getUpdates item with callback_query, else None (then answer
    with ``refuse`` using ``callback_query_id``). allowed_updates must include callback_query."""
    q = _d(update.get("callback_query"))
    uid = _d(q.get("from")).get("id")
    cb = parse_and_verify(
        secret, str(q.get("data", "")), uid if isinstance(uid, int) else None, expected_user_id
    )
    if cb is None:
        return None
    msg = _d(q.get("message"))
    chat_id, mid = _d(msg.get("chat")).get("id"), msg.get("message_id")
    return Callback(
        cb.action,
        cb.card,
        str(q["id"]),
        chat_id if isinstance(chat_id, int) else None,
        mid if isinstance(mid, int) else None,
        cb.version,
    )
