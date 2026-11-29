# Helmi — инвентарь фич и их статус (29.11.2026, ~22:50)

Статусы: **LIVE ✅** — проверено на настоящем Telegram/Google (дата); **WORKS 🟢** — код + зелёные тесты/e2e, вживую не проверяли; **REPLAY 🟡** — только в replay-сценарии; **PARTIAL 🟠** — частично; **NOT BUILT ⚪** — только в спеке.

Источники LIVE: `docs/STATUS.md` («ПЕРЕДАЧА ДЕЛ 29.11 21:30»), `docs/live-checklist-28.md` (колонка «Итог»), факты прогона 29.11 21:58–22:30 от главной сессии. «Очки» в LIVE — Windows-симулятор Even Hub на живом бэкенде, не железо.

Прогнано в этой сессии (на рабочем дереве `night-27`, с незакоммиченными правками `bot.py`, `app.ts`):
- бэкенд: `.venv/bin/python -m pytest -q` по 40 файлам (handoff, memory, memory_facts, drive, style, promises, promises_due, meetings, groups, groups_flow, gmail, google, recipes, pause, undo, lang, lang_auto, bot, bot_cards, bot_flow, factory_v2, factory_v2_api, plugin_signin, phone_agents, chat_policy, privacy_f27, folder_scope, first_minute, executor, outgoing_withdraw, stt, mcp, multiuser, errands, item_act, sprites, group_folder_send, live, agents_cp4, replay_cp5) → **548 passed**, 7 warnings, 126 с.
- очки: `pnpm -C glasses exec vitest run` views, item.v4, card.acts, idle, agent, app → **123 passed** (6 файлов).
- Не прогонял: `test_agent_runtime.py` (веб-поиск), e2e `cp-5` (по STATUS: `RESULT: ok` ru+en на `cda7907`, не на HEAD).

## 1. Все фичи

| Фича (EN) | Что делает | Статус | Чем подтверждено | Где в коде |
|---|---|---|---|---|
| **Подключение и вход** |||||
| Sign in by link | Ссылка `/m/link` (QR) открывает телефонную страницу и учётку | LIVE ✅ 29.11 | STATUS 21:30: вход по ссылке с нуля | `backend/nod/phone.py`, `phone_pages.py` |
| Telegram account connect | Вход в свой Telegram номером/кодом (или QR + облачный пароль) | LIVE ✅ 29.11 | STATUS 21:30 (код вводится руками — ограничение Telegram) | `tg_login.py`, `tg_web.py`, `adapters/tg_client.py` |
| Code-free plugin sign-in | Плагин без кода сопряжения сам заводит учётку, вход в Telegram на телефоне | WORKS 🟢 | `test_plugin_signin.py` passed; verifier в симуляторе 29.11 04:30 PASS (временная БД) | `plugin_signin.py`, `glasses/src/api/` |
| Glasses pairing code | Очки показывают 6 цифр, телефон их вводит — очки привязаны к юзеру | LIVE ✅ 29.11 | STATUS 21:30; checklist-28 1.1 ✅ | `gateway.py`, `glasses/src/ui/screens/pairing.ts` |
| Offline / reconnect screen | «Нет связи с Helmi · Переподключаюсь…», потом снова работа | LIVE ✅ 29.11 | checklist-28 0.4 ✅ (бэкенд лежал 35 с) | `glasses/src/ui/screens/offline.ts` |
| Google connect | OAuth: Calendar, Gmail, Drive одним подключением | LIVE ✅ 29.11 | STATUS 21:30 | `google_auth.py` |
| Onboarding + first minute | 6 шагов; «первая минута» — 4 числа по вчерашним чатам + 2–3 агента под тебя | LIVE ✅ 29.11 | STATUS 21:30 (онбординг с нуля, фикс продолжения); `test_first_minute.py` passed | `first_minute.py`, `phone_pages*.py` |
| **Агенты** |||||
| Agents created from words | Описал агента фразой → адаптивные вопросы → черновик → «Создать» | LIVE ✅ 29.11 | STATUS 21:30: «Разбор клиентов» с телефона; `test_factory_v2*.py` passed | `agent/factory.py`, `agent_ctl.py`, `factory_api.py` |
| «Enough, just do it» | «Хватит, делай» на любом шаге — додуманное помечено «(предположил)» | WORKS 🟢 | `test_factory_v2.py` passed | `agent/factory.py` |
| Mandatory trial run | «На последних сообщениях сработал бы N раз» + 1–3 примера до найма | LIVE ✅ 29.11 | STATUS 21:30 (пробник нашёл 3 чата) | `trial.py` |
| Telegram folder as agent scope | Папка Telegram = зона агента и разрешение читать её группы | LIVE ✅ 29.11 | STATUS 21:30; `test_folder_scope.py`, `test_group_folder_send.py` passed | `chat_rules.py`, `chat_policy.py` |
| Voice agent creation | Удержание на очках → голосом описал агента → нанят | PARTIAL 🟠 | путь WAV→WS проверен (агент «Обещания» нанят), микрофон Windows-симулятора не работает, анкету на очках не видели | `stt.py`, `glasses/src/audio/`, `ui/screens/newagent.ts` |
| One-phrase agent edit | Фраза «пиши суше» переписывает агента и пересобирает висящую карточку | WORKS 🟢 | `test_agents_cp4.py`, `test_phone_agents.py` passed; голосом вживую нет (микрофон) | `agent_ctl.py` (edit) |
| Edit history + rollback | История правок агента, откат к любой версии | WORKS 🟢 | `test_agents_cp4.py`, `test_phone_agents.py` passed | `agent_ctl.py` (`rollback`), `agents.py` |
| Agent temper | Характер агента меняет его фразы на очках, не меняет ответы от твоего имени | WORKS 🟢 | `test_factory_v2*.py` passed | `agent/spec.py`, `agent/factory.py` |
| Agent page on phone | Правила, где работает, история, пауза, «как выглядит в очках» | WORKS 🟢 | `test_phone_agents.py` passed; P0 «Создать» подтверждён Playwright на живом стенде 29.11 | `phone_agents.py`, `phone_pages_c.py` |
| Suggested agent templates | Готовые агенты в онбординге, под твои чаты | WORKS 🟢 | `test_onb2_suggested.py` (не прогонял), `test_first_minute.py` passed | `first_minute.py` |
| Share agent by link | «Поделиться» → ссылка в бота → друг импортирует агента без твоих данных | WORKS 🟢 | `test_recipes.py` passed; API проверен, вживую нет | `recipes.py` |
| Pixel characters per agent | У каждого агента свой пиксельный персонаж на очках и телефоне | LIVE ✅ 29.11 | checklist-28 1.1 ✅ (симулятор); `test_sprites.py` passed | `sprites.py`, `glasses/src/assets/`, `tools/sprites/` |
| **Входящие и ответы** |||||
| Inbox agent drafts replies | Сообщение в личке → карточка: кто, суть, черновик ответа | LIVE ✅ 29.11 | checklist-28 4.2 ✅; прогон 21:58–22:30 | `agent/inbox.py`, `agent/triage.py`, `ingest.py` |
| Replies in your own style | Черновик по 50 твоим последним текстам в этом чате | LIVE ✅ 29.11 | лог «style samples: chat …, 50 texts», ответы живые; `test_style.py` passed | `style.py`, `agent/inbox.py` (`my_style`) |
| One tap to send, 5 s undo | Тап → 5 с «Отменить» → отправка → чек | LIVE ✅ 29.11 | checklist-28 4.1/4.2 ✅ (`tg.send_message ok in 946 ms`); `test_undo.py` passed | `executor.py`, `queue.py`, `glasses/src/ui/screens/sending.ts` |
| Agent never sends by itself | Только `read_*`/`propose_*`; запись — только исполнитель по `approved` | WORKS 🟢 | `test_executor.py` passed; хук `guard-invariants` | `executor.py` |
| Card leaves when you replied yourself | Ответил с телефона сам — карточка исчезает с очков | WORKS 🟢 | `test_outgoing_withdraw.py` passed | `ingest.py` |
| Card menu: change / later / don't read | Меню карточки: изменить, позже, пропустить, больше не читать чат | WORKS 🟢 | `card.acts.test.ts`, `test_item_dismiss.py` (не прогонял), `test_item_act.py` passed | `glasses/src/ui/screens/card.ts`, `items.py` |
| Group mentions → card | В группе карточка только на @-упоминание, ответ тебе, имя (латиница/кириллица) | LIVE ✅ 29.11 | прогон 21:58–22:30 (@-упоминание, реплай, «ilian»); `test_groups*.py` passed | `groups.py` |
| Group reply as a quote-reply | Ответ уходит реплаем на исходное сообщение группы | LIVE ✅ 29.11 | прогон 21:58–22:30 | `executor.py`, `adapters/telegram.py` |
| Group digests | Сводка группы: 1–3 фразы + «тебя ждут: N», не чаще раза в 2 ч | WORKS 🟢 | `test_groups.py`, `test_groups_flow.py` passed; вживую нет | `groups.py` (`digest_line`) |
| Gmail replies | Письмо от человека → карточка с ответом → отправка по тапу | PARTIAL 🟠 | `test_gmail.py` passed; вживую Google отвечает 403 (вероятно, Gmail API не включён в Cloud-проекте) | `gmail_ingest.py`, `adapters/gmail.py` |
| Web search in drafts | Агент ищет в вебе, когда ответу нужны факты | WORKS 🟢 (тест не прогнан) | `test_agent_runtime.py` есть, не прогонял; включено только в `live` | `agent/claude.py` (`web_search_20250305`), `settings.py` |
| **Поручения и календарь** |||||
| Agent-to-agent handoff | Входящие сами передают просьбу о встрече Поручениям, дальше Календарь | LIVE ✅ 29.11 | STATUS 21:30 (Кристина); `test_handoff.py` passed | `handoff.py` |
| Calendar-aware time proposal | Свободное время считается по Google Календарю | LIVE ✅ 29.11 | прогон 21:58–22:30 (Дипломат) | `agent/errands.py`, `adapters/gcal.py` |
| Message + event in one tap | «Предложить 17:00» → сообщение ушло + событие в календаре | LIVE ✅ 29.11 | прогон 21:58–22:30 (личка и группа) | `agent/errands.py`, `executor.py` |
| Promise detector | «Завтра позвоню» / «акты будут в пятницу» записываются как обещания | LIVE ✅ 29.11 | STATUS 21:30; `test_promises.py` passed | `promises.py` |
| Due promise → errand | Срок обещания пришёл → дело в Поручениях | WORKS 🟢 | `test_promises_due.py` passed; вживую срок не наступал | `promises.py` |
| Pre-meeting brief | Перед встречей — карточка с открытыми обещаниями в обе стороны | WORKS 🟢 | `test_meetings.py` passed | `meetings.py` |
| **База знаний** |||||
| Helmi Memory on Google Drive | Папка «Helmi Memory» на твоём Диске, агенты читают свои разделы | PARTIAL 🟠 | папка создана вживую 29.11; что агент взял факт из файла — вживую не проверено; `test_memory.py`, `test_drive.py` passed | `memory.py`, `adapters/gdrive.py` |
| Learned facts with approval | «Что Helmi узнал»: ✓ → строка в документе, ✗ → ничего | WORKS 🟢 | `test_memory_facts.py` passed | `memory.py` (`propose_fact`/`confirm_fact`) |
| Files into memory | Загрузка файла с телефона/компа в «Файлы»; агент прикладывает его в ответ | WORKS 🟢 | `test_files_upload.py` (не прогонял), `test_memory.py` passed | `memory.py` (`add_file`/`find_file`) |
| MCP endpoint for your other AIs | Claude/ChatGPT/Cursor кладут файлы в Helmi Memory по личному ключу | WORKS 🟢 | `test_mcp.py` passed | `mcp.py` |
| **Очки** |||||
| Glasses home with agent tiles | Главный экран: плитки-персонажи, бегущая строка статуса, «+ Новый агент» | LIVE ✅ 29.11 | checklist-28 1.1 ✅; `idle.test.ts` passed | `glasses/src/ui/screens/idle.ts` |
| Prompter (S14) | Суфлёр для выступления: текст кусками, свайп — следующий | WORKS 🟢 | `views.test.ts` («F14 prompter (S14)») passed; вживую не проверен | `glasses/src/ui/screens/item.ts`, `views.ts` |
| Phone page inside the plugin | Телефонная страница `/m` открывается прямо в плагине | PARTIAL 🟠 | Linux-симулятор — работает; Windows-симулятор течёт/не кликается, на стенде выключено | `glasses/src/phone/`, `phone_api.py` |
| **Без очков и контроль** |||||
| Telegram bot without glasses | Карточка в боте: «Отправить / Изменить / Пропустить / Больше не читать» | PARTIAL 🟠 | `test_bot*.py` passed; вживую карточка не пришла 29.11 (разбирается: WS симулятора не закрывается) | `bot.py`, `bot_cards.py`, `notify.py` |
| Pause with catch-up | Пауза; после неё «Пока был на паузе, пришло N. Разобрать?» | WORKS 🟢 | `test_pause.py` passed | `phone_api.py`, `live.py` |
| Privacy read modes | 4 режима чтения; запрещённый чат отсекается до ИИ, БД и логов | WORKS 🟢 | `test_chat_policy.py`, `test_privacy_f27.py` passed (CANARY) | `chat_policy.py`, `chat_rules.py` |
| «What Helmi read today» | Счётчики прочитанного по чатам, без текстов | WORKS 🟢 | `test_privacy_f27.py` passed | `phone_pages*.py`, `chat_policy.py` |
| Interface language auto | ru/en/uz: язык из Telegram (очки) и браузера (телефон), смена вручную | WORKS 🟢 | `test_lang.py`, `test_lang_auto.py` passed; ru выставлен вживую | `lang.py`, `langs.py`, `glasses/src/copy.ts` |
| Daily spend limit | Лимит расхода на юзера; сверх — «Helmi отдыхает до завтра» | WORKS 🟢 | `test_multiuser.py` passed | `spend.py` |
| Multi-user | Свои сессии Telegram, токены Google и карточки на каждого юзера | WORKS 🟢 | `test_multiuser.py` passed | `users.py`, `live.py` |
| Replay demo mode | Сценарий без сети: одна команда для жюри | REPLAY 🟡 (это и есть фича) | `test_replay_cp5.py` passed; e2e cp-5 ru/en `RESULT: ok` на `cda7907` | `replay.py`, `tools/` |
| Evening summary | Вечерний итог дня | NOT BUILT ⚪ | SHOULD в spec-v2 F17; греп «evening», «вечерн» по `backend/nod` — только час срока обещаний | — |
| Voice question → web answer | Спросил голосом — ответ с веб-поиском | NOT BUILT ⚪ | бэклог STATUS 21:30 | — |
| Bring your own AI key | Свой ключ ИИ | NOT BUILT ⚪ | COULD spec-v2 F22; греп `byok` в `settings.py` — пусто | — |
| Android web push | Пуш с кнопкой «Отправить» | NOT BUILT ⚪ | COULD tz-v3 F26-6 | — |

## 2. Короткие ответы

| Вопрос | Ответ | Доказательство |
|---|---|---|
| Входящие сами передают просьбу о встрече Поручениям? | **LIVE** | 29.11: Кристина → Входящие → Поручения → Календарь (STATUS 21:30), `test_handoff.py` passed |
| Агент берёт факты из моих файлов на Диске? | **WORKS** | папка «Helmi Memory» создана вживую, но факт из файла вживую не проверяли; `test_memory.py`, `test_drive.py` passed |
| Друг тапает ссылку → у него такой же агент? | **WORKS** | `test_recipes.py` passed, API проверен; вторым юзером вживую нет |
| Правка агента одной фразой голосом? | **WORKS** | правка фразой — `test_agents_cp4.py`/`test_phone_agents.py` passed; голосом вживую нет (микрофон симулятора) |
| Ответы в стиле автора? | **LIVE** | 29.11 лог «style samples: chat …, 50 texts», `test_style.py` passed |

## 3. Топ-10 отличий от «Telegram-инбокс в очках + ИИ-черновик»

| # | Фича | Статус | Почему выделяет |
|---|---|---|---|
| 1 | Agent-to-agent handoff | LIVE | агенты сами передают дело друг другу, пользователь видит одну готовую карточку |
| 2 | Message + event in one tap | LIVE | один тап делает два действия в двух системах (Telegram + Google Calendar) |
| 3 | Agents created from words + trial run | LIVE | агент описан фразой и до найма показывает, что сделал бы на твоих вчерашних сообщениях |
| 4 | Calendar-aware time proposal | LIVE | встречу предлагает по реальному свободному времени |
| 5 | Promise detector | LIVE | замечает обещания в переписке, срок → дело (срок — WORKS) |
| 6 | Telegram folder as agent scope | LIVE | зона агента — твоя папка Telegram, она же граница приватности |
| 7 | Group mentions → card, quote-reply | LIVE | из шумной группы вытаскивает только то, что ждёт тебя, ответ — реплаем |
| 8 | Replies in your own style | LIVE | черновик по твоим 50 последним текстам в этом чате |
| 9 | One-phrase agent edit + history/rollback | WORKS | агента правят фразой, каждая правка откатывается |
| 10 | Share agent by link | WORKS | агента передают другу ссылкой, без твоих чатов и памяти |
