---
name: nod-telegram
description: Работа с Telegram в Nod через Telethon — вход, сессия, allowlist, приём новых сообщений и голосовых, отправка только из executor, лимиты и риск бана, приватность. Используй для задач в backend/nod/ingest, adapters/telegram и executor.
---
# Telegram в Nod

- Библиотека: Telethon (MTProto, личный аккаунт). Бот-API не подходит — бот не видит личные чаты.
- Вход: `backend/nod/tg_login.py` — интерактивно, код из Telegram вводит **Илиан**. Сессия в `TELEGRAM_SESSION_PATH` (в `.gitignore`, читать агентам запрещено). Агент никогда не вводит коды и пароли.
- Только **второй номер** Илиана. Никаких рассылок, массовых действий и вступлений в чаты.
- Приём: `events.NewMessage(incoming=True)` с фильтром по allowlist (`NOD_CHAT_ALLOWLIST`), только личные чаты в MVP. Голосовые (`message.voice`) — скачать в память/временный файл → STT → удалить.
- Отправка: только `adapters/telegram.py`, вызывается только `executor.py` для карточки `approved`. Перед отправкой — человеческая пауза 0.5–1.5 с. Обработать `FloodWaitError` (подождать указанное время, карточка в `executing`, не повторять бесконечно).
- `read_chat` / `my_style`: `client.get_messages(chat, limit=…)`; свои сообщения — `out=True`. Не тянуть больше нужного.
- Поиск чата по имени (`find_chat`): по диалогам и контактам, нечётко, с транслитом кириллица ↔ латиница.
- Логи: id чата и сообщения, длина. Текстов нет.
- Актуальные сигнатуры Telethon проверяй через `scout` (https://docs.telethon.dev), а не по памяти.
