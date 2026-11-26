# ruff: noqa: RUF001  # Cyrillic phrases for the ru interface
"""Short system phrases that reach the glasses (card errors, command card, catch-up card) by
NOD_LANG. The agents write their own text; these are the ones the system writes itself."""

from typing import Literal

Lang = Literal["en", "ru"]

PHRASES: dict[str, dict[str, str]] = {
    "en": {
        "not_approved": "Not approved",
        "not_supported": "Not supported",
        "tg_unavailable": "Telegram unavailable",
        "chat_not_allowed": "Chat not allowed",
        "cal_failed": "Calendar failed",
        "sent_part": "Sent part; {err}",
        "internal": "Internal error",
        "unknown_result": "Unknown result",
        "google_off": "Google isn't connected",
        "tg_off": "Telegram isn't connected",
        "agent_failed": "Agent: {code}",
        "failed": "Failed",
        "command_from": "You",
        "command_gist": "You asked: ",
        "command_proposal": "Noted",
        "catch_up_gist": "While paused: {n} messages",
        "catch_up_gist_one": "While paused: 1 message",
        "catch_up_proposal": "Go through them?",
        "catch_up_preview": "Tap: read and sort them. Double tap: skip, nothing is read.",
    },
    "ru": {
        "not_approved": "Не одобрено",
        "not_supported": "Не поддерживается",
        "tg_unavailable": "Telegram недоступен",
        "chat_not_allowed": "Чат не разрешён",
        "cal_failed": "Календарь не ответил",
        "sent_part": "Часть отправлена; {err}",
        "internal": "Внутренняя ошибка",
        "unknown_result": "Результат неизвестен",
        "google_off": "Google не подключён",
        "tg_off": "Telegram не подключён",
        "agent_failed": "Агент: {code}",
        "failed": "Не получилось",
        "command_from": "Ты",
        "command_gist": "Ты просил: ",
        "command_proposal": "Принято",
        "catch_up_gist": "Пока на паузе: {n} сообщ.",
        "catch_up_gist_one": "Пока на паузе: 1 сообщение",
        "catch_up_proposal": "Разобрать?",
        "catch_up_preview": "Тап: прочитать и разобрать. Двойной тап: пропустить, ничего не читаю.",
    },
}


def t(lang: str, key: str, **kw: object) -> str:
    return PHRASES[lang][key].format(**kw) if kw else PHRASES[lang][key]
