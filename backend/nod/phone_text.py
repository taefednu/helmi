# ruff: noqa: RUF001  # user-facing Russian strings
"""All strings of the phone pages, one dictionary per language (F21-1). ``ui_lang`` picks one."""

TEXT = {
    "en": {
        "tg": "Telegram",
        "google": "Google",
        "soon": "soon",
        "soon_info": "Not ready yet. It will come later; nothing is faked in the meantime.",
        "show_qr": "Show QR",
        "no_tg": "Telegram is not available right now.",
        "link_off": "No tunnel address. Start tools/tunnel.sh first.",
        "link_hint": "Scan with the phone or open the link there. Valid for {n} min, once.",
        "bad_link": "This link is used or expired. Get a new one on the laptop: /m/link.",
        "no_session": "Open the link from the laptop page /m/link.",
        # main
        "agents": "Your agents",
        "agent_inbox": "Inbox",
        "agent_inbox_sub": "Prepares replies to new messages",
        "agent_errands": "Errands",
        "agent_errands_sub": "Does things you ask for",
        "pause_note": "The switch pauses both agents (one global pause for now).",
        "new_agent": "+ New agent",
        "templates": "Agent templates",
        "step1": "1. Connect Telegram",
        "step2": "2. Connect Google (optional)",
        "step3": "3. Agents are already working",
        "kb": "Knowledge base",
        "connections": "Connections",
        "exclusions": "Exclusions",
        "privacy": "Privacy",
        # connections
        "main_h": "Main",
        "more_h": "More",
        "on": "Connected",
        "off": "Not connected",
        "excl_count": "{n} chats in exclusions",
        "google_sub": "Calendar, Drive: only the Helmi folder",
        "connect": "Connect",
        "web": "Web search",
        "gmail": "Gmail",
        "notion": "Notion",
        "mcp": "Your own MCP server",
        # telegram
        "tg_lead": "Helmi sees new messages to prepare replies. It sends only after your tap "
        "in the glasses.",
        "does_h": "What it does",
        "does": "Reads new private messages and your own replies (for promises), prepares "
        "drafts, sends only after your tap.",
        "doesnt_h": "What it does not do",
        "doesnt": "Does not store your chats, does not send photos to the AI, does not see "
        "excluded chats.",
        "open_tg": "Open Telegram and allow",
        "other_device": "Telegram on another device?",
        "tg_connected": "Telegram is connected",
        "tg_quiet": "You can silence chats you do not want Helmi to read.",
        "add_excl": "Add exclusions",
        "pw_prompt": "Your account has a cloud password. Enter it:",
        "pw_send": "Sign in",
        "pw_bad": "Wrong password. Try again.",
        # exclusions
        "excl_lead": "Helmi reads private chats except the ones switched off, and groups only "
        "when switched on.",
        "search": "Search chats",
        "excl_off": "Telegram is not connected yet. Connect it first.",
        "excl_err": "Could not save. Try again.",
        "reads": "Helmi reads this chat",
        # privacy
        "p_read_h": "What Helmi reads",
        "p_read": "New private messages and your replies, and groups you allowed. Not bots, "
        "channels, service or archived chats, not excluded chats.",
        "p_goes_h": "Where it goes",
        "p_goes": "The text of a message goes to the Anthropic AI to prepare a draft. We do "
        "not store it.",
        "p_not_h": "What is not stored",
        "p_not": "Chat texts and voice recordings. Audio is deleted right after it is "
        "transcribed. No keys are kept in the glasses plugin.",
        "p_off_h": "How to turn it off",
        "p_off": "Pause the agents on the main page, switch chats off in Exclusions, or "
        "disconnect Telegram in its settings.",
    },
    "ru": {
        "tg": "Telegram",
        "google": "Google",
        "soon": "скоро",
        "soon_info": "Пока не готово. Появится позже; ничего не имитируем.",
        "show_qr": "Показать QR",
        "no_tg": "Telegram сейчас недоступен.",
        "link_off": "Нет адреса туннеля. Сначала запусти tools/tunnel.sh.",
        "link_hint": "Отсканируй телефоном или открой ссылку там. Действует {n} мин, один раз.",
        "bad_link": "Ссылка уже использована или истекла. Новая на ноутбуке: /m/link.",
        "no_session": "Открой ссылку со страницы ноутбука /m/link.",
        # main
        "agents": "Твои агенты",
        "agent_inbox": "Входящие",
        "agent_inbox_sub": "Готовит ответы на новые сообщения",
        "agent_errands": "Поручения",
        "agent_errands_sub": "Делает то, о чём ты просишь",
        "pause_note": "Переключатель ставит на паузу обоих агентов (пока одна общая пауза).",
        "new_agent": "+ Новый агент",
        "templates": "Шаблоны агентов",
        "step1": "1. Подключи Telegram",
        "step2": "2. Подключи Google (по желанию)",
        "step3": "3. Агенты уже работают",
        "kb": "База знаний",
        "connections": "Подключения",
        "exclusions": "Исключения",
        "privacy": "Приватность",
        # connections
        "main_h": "Основное",
        "more_h": "Ещё",
        "on": "Подключено",
        "off": "Не подключено",
        "excl_count": "Чатов в исключениях: {n}",
        "google_sub": "Календарь, Диск — только папка Helmi",
        "connect": "Подключить",
        "web": "Веб-поиск",
        "gmail": "Gmail",
        "notion": "Notion",
        "mcp": "Свой MCP-сервер",
        # telegram
        "tg_lead": "Helmi видит новые сообщения, чтобы готовить ответы. Отправляет только "
        "после твоего тапа в очках.",
        "does_h": "Что делает",
        "does": "Читает новые личные сообщения и твои ответы (для обещаний), готовит "
        "черновики, отправляет только после тапа.",
        "doesnt_h": "Чего не делает",
        "doesnt": "Не хранит переписку, не отправляет фото в ИИ, не видит чаты-исключения.",
        "open_tg": "Открыть Telegram и разрешить",
        "other_device": "Telegram на другом устройстве?",
        "tg_connected": "Telegram подключён",
        "tg_quiet": "Чаты, которые Helmi читать не нужно, можно отключить.",
        "add_excl": "Добавить исключения",
        "pw_prompt": "У аккаунта есть облачный пароль. Введи его:",
        "pw_send": "Войти",
        "pw_bad": "Неверный пароль. Попробуй ещё раз.",
        # exclusions
        "excl_lead": "Helmi читает личные чаты, кроме выключенных, а группы — только включённые.",
        "search": "Найти чат",
        "excl_off": "Telegram ещё не подключён. Сначала подключи его.",
        "excl_err": "Не удалось сохранить. Попробуй ещё раз.",
        "reads": "Helmi читает этот чат",
        # privacy
        "p_read_h": "Что читается",
        "p_read": "Новые личные сообщения и твои ответы, а также группы, которые ты разрешил. "
        "Не боты, не каналы, не служебные и не архивные чаты, не чаты-исключения.",
        "p_goes_h": "Куда уходит",
        "p_goes": "Текст сообщения уходит в ИИ Anthropic, чтобы подготовить черновик. "
        "Мы его не храним.",
        "p_not_h": "Что не хранится",
        "p_not": "Тексты переписки и голосовые записи. Аудио удаляется сразу после "
        "расшифровки. Ключей в плагине очков нет.",
        "p_off_h": "Как выключить",
        "p_off": "Поставь агентов на паузу на главной, выключи чаты в «Исключениях» или "
        "отключи Telegram в его настройках.",
    },
}
