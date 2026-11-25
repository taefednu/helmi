# Что Илиан делает руками (агенты это сделать не могут)

Агенты не вводят пароли, коды из SMS/Telegram и не создают аккаунты. Ключи кладёшь сам в `backend/.env` (копия `.env.example`). Агентам `.env` читать запрещено.

| # | Что | Где | Когда нужно |
|---|---|---|---|
| 1 | Ключ Anthropic API → `ANTHROPIC_API_KEY` | https://console.anthropic.com | фаза 4 (агент) |
| 2 | **Второй номер Telegram** для разработки и демо (не основной: риск бана за автоматизацию) | любая SIM / eSIM | фаза 3 |
| 3 | `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` для второго номера | https://my.telegram.org → API development tools | фаза 3 |
| 4 | Вход в Telegram: `cd backend && uv run python -m nod.tg_login`, ввести код из Telegram | терминал | фаза 3 |
| 5 | Ключ STT-провайдера (выбор — в фазе 3; пока открыт, `kb/open-questions.md` #3) | сайт провайдера | фаза 3 |
| 6 | Google Calendar: проект в Google Cloud Console → включить Calendar API → OAuth consent screen (External, тестовый пользователь — твой Gmail) → Credentials → OAuth client ID → тип **Desktop app** → скачать JSON в `backend/secrets/google_client.json` | https://console.cloud.google.com | фаза 4 |
| 7 | Первый вход в Google: `uv run python -m nod.google_login` → откроется браузер → разрешить | ноутбук | фаза 4 |
| 8 | Чаты: личные читаются все. В `backend/.env`: `NOD_GROUP_ALLOWLIST` — группы, которые агент читает; `NOD_CHAT_BLOCKLIST` — чаты, которые не трогать никогда (username или id через запятую; можно пусто) | `.env` | фаза 3 |
| 9 | Согласие людей, которые попадут в демо (Амаль — встреча; друг с голосовым — любой согласившийся, имя не фиксируем; Игорь — получатель голосовой команды) | лично | до фазы 6 |
| 10 | Сдача на DoraHacks: Submit Build, ссылка на репо, видео, описание | dorahacks.io | 29.11 |

Если очки появятся: Even Realities App → включить режим разработчика (Even Hub → Scan QR), телефон и ноутбук в одной сети без изоляции клиентов.
