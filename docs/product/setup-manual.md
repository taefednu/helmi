# Что Илиан делает руками (агенты это сделать не могут)

Агенты не вводят пароли, коды из SMS/Telegram и не создают аккаунты. Ключи кладёшь сам в `backend/.env` (копия `.env.example`). Агентам `.env` читать запрещено.

| # | Что | Где | Когда нужно |
|---|---|---|---|
| 1 | Ключ Anthropic API → `ANTHROPIC_API_KEY` | https://console.anthropic.com | фаза 4 (агент) |
| 2 | ~~Второй номер Telegram~~ устарело 25.11: тестируем на основном аккаунте (`decisions.md`) | — | — |
| 3 | `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` — ключ **приложения Nod**, получаешь один раз как разработчик → вписать в `backend/.env` | https://my.telegram.org → API development tools | фаза 3 |
| 4 | Подключить Telegram по QR: запустить бэкенд, открыть на ноутбуке `http://localhost:8787/telegram`, в Telegram → Настройки → Устройства → Подключить устройство → отсканировать QR. Запасной вариант: `cd backend && uv run python -m nod.tg_login` и код из Telegram | ноутбук + телефон | фаза 3 |
| 5 | Ключ STT: `GROQ_API_KEY` и/или `OPENAI_API_KEY` (оба — для сравнения), `STT_PROVIDER=groq` или `openai` — какой работает | https://console.groq.com · https://platform.openai.com | фаза 3 |
| 6 | Google: ⚠️ ПОПРАВКА (26.11) — актуальная инструкция `setup-google.md`. Было: проект в Google Cloud Console → включить Calendar API → OAuth consent screen (External, тестовый пользователь — твой Gmail) → Credentials → OAuth client ID → тип **Desktop app** → скачать JSON в `backend/secrets/google_client.json` | https://console.cloud.google.com | фаза 4 |
| 7 | Первый вход в Google: `uv run python -m nod.google_login` → откроется браузер → разрешить | ноутбук | фаза 4 |
| 8 | Чаты: личные читаются все. В `backend/.env`: `NOD_GROUP_ALLOWLIST` — группы, которые агент читает; `NOD_CHAT_BLOCKLIST` — чаты, которые не трогать никогда (username или id через запятую; можно пусто) | `.env` | фаза 3 |
| 9 | Согласие людей, которые попадут в демо (Амаль — встреча; друг с голосовым — любой согласившийся, имя не фиксируем; Игорь — получатель голосовой команды) | лично | до фазы 6 |
| 10 | Сдача на DoraHacks: Submit Build, ссылка на репо, видео, описание | dorahacks.io | 29.11 |

Если очки появятся: Even Realities App → включить режим разработчика (Even Hub → Scan QR), телефон и ноутбук в одной сети без изоляции клиентов.
