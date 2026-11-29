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
        "gmail_off": "Gmail isn't connected: reconnect Google",
        "mail_failed": "Couldn't send the email. Retry?",
        "mail_unsure": "Not sure the email went out. Check Gmail.",
        "mail_tag": "Email",
        "tg_off": "Telegram isn't connected",
        "agent_failed": "Agent: {code}",
        "failed": "Failed",
        "sent_to": "Sent to {name}",
        "link_sent_to": "Link sent to {name}",
        "command_from": "You",
        "command_gist": "You asked: ",
        "command_proposal": "Noted",
        "catch_up_gist": "While Inbox was paused, {n} {w} came in.",
        "msg_one": "message",
        "msg_few": "messages",
        "msg_many": "messages",
        "catch_up_proposal": "Go through them?",
        "catch_up_preview": "Tap: read and sort them. Double tap: skip, nothing is read.",
        "meet_title": "Meeting: {n}",
        "meet_line": "In {m} min",
        "meet_mine": "You promised: {w}.",
        "meet_theirs": "{n} promised: {w}.",
        "meet_ask": "Remind {n}?",
        "meet_nudge": "Hi! Before we meet: {w}. Can you?",
        "meet_done": "Done",
        "rolled_back": "Reverted",
        "instruction_changed": "Instruction changed",
        "rules_changed": "Rules changed",
        "scope_all": "All private chats",
        "scope_chats": "Chats: {names}",
        "scope_chats_none": "Chosen chats",
        "scope_unresolved": "No chat found: {names}",
        "scope_folder": "Folder “{title}”",
        "calls_none": "I never call you",
        "calls_when": "I call you: {when}",
        "call_title": "{n} needs you",
        "digest_title": "Group digest",
        "call_line": "The agent hands this to you",
        "resting_bot": "Helmi is resting until tomorrow: the daily limit is used up.",
        "bot_welcome": "Hi! Open this link on your phone to connect your Telegram: {url}",
        "bot_welcome_off": "Hi! Helmi cannot give you a sign-in link right now. Try again later.",
        "bot_known": "Hi! This chat is now where Helmi writes to you.",
        "bot_full": "Hi! We are not taking new people today. Please come back tomorrow.",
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
        "gmail_off": "Gmail не подключён: переподключи Google",
        "mail_failed": "Не получилось отправить письмо. Повторить?",
        "mail_unsure": "Не знаю, ушло ли письмо. Проверь в Gmail.",
        "mail_tag": "Письмо",
        "tg_off": "Telegram не подключён",
        "agent_failed": "Агент: {code}",
        "failed": "Не получилось",
        "sent_to": "Отправлено: {name}",
        "link_sent_to": "Ссылка отправлена: {name}",
        "command_from": "Ты",
        "command_gist": "Ты просил: ",
        "command_proposal": "Принято",
        "catch_up_gist": "Пока «Входящие» были на паузе, пришло {n} {w}.",
        "msg_one": "сообщение",
        "msg_few": "сообщения",
        "msg_many": "сообщений",
        "catch_up_proposal": "Разобрать?",
        "catch_up_preview": "Тап: прочитать и разобрать. Двойной тап: пропустить, ничего не читаю.",
        "meet_title": "Встреча: {n}",
        "meet_line": "Через {m} мин",
        "meet_mine": "Ты обещал: {w}.",
        "meet_theirs": "{n} обещал: {w}.",
        "meet_ask": "Напомнить {n}?",
        "meet_nudge": "Привет! Перед встречей: {w}. Когда сможешь?",
        "meet_done": "Готово",
        "rolled_back": "Вернул прежнее",
        "instruction_changed": "Изменена инструкция",
        "rules_changed": "Изменены правила",
        "scope_all": "Все личные чаты",
        "scope_chats": "Чаты: {names}",
        "scope_chats_none": "Выбранные чаты",
        "scope_unresolved": "Не нашёл чат: {names}",
        "scope_folder": "Папка «{title}»",
        "calls_none": "Тебя не зову",
        "calls_when": "Зову тебя: {when}",
        "call_title": "Нужен ты: {n}",
        "digest_title": "Сводка группы",
        "call_line": "Агент передаёт это тебе",
        "resting_bot": "Helmi отдыхает до завтра: дневной лимит исчерпан.",
        "bot_welcome": "Привет! Открой ссылку на телефоне, чтобы подключить свой Telegram: {url}",
        "bot_welcome_off": "Привет! Сейчас не могу дать ссылку для входа. Попробуй позже.",
        "bot_known": "Привет! Теперь Helmi пишет тебе сюда.",
        "bot_full": "Привет! Сегодня новых участников больше не берём. Загляни завтра.",
    },
}


def t(lang: str, key: str, **kw: object) -> str:
    return PHRASES[lang][key].format(**kw) if kw else PHRASES[lang][key]


def catch_up_gist(lang: str, n: int) -> str:
    """S15 sentence with the count and the right noun form (ru: 1 / 2-4 / 5+, 11-14 are 5+)."""
    form = "many"
    if n % 10 == 1 and n % 100 != 11:
        form = "one"
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        form = "few"
    if lang == "en":
        form = "one" if n == 1 else "many"
    return t(lang, "catch_up_gist", n=n, w=t(lang, f"msg_{form}"))
