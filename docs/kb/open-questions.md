# Открытые вопросы Nod

Вопрос — кому — с какого числа. Закрытый — зачеркнуть и дописать ответ. «Расхождение» — документы противоречат друг другу; источники не правим без решения.

## Ждут Илиана (решения)
| # | Вопрос | Кому | С |
|---|---|---|---|
| 1 | Стек (Vite+TS / Python 3.12 + FastAPI + Telethon + anthropic / SQLite) — подтверждаешь? Каркас фазы 0 уже на нём, всё зелёное | Илиан | 25.11 |
| 2 | Интерфейс очков на английском, ответы агента — на языке чата — подтверждаешь? | Илиан | 25.11 |
| 3 | STT-провайдер: Groq / OpenAI / Deepgram — какие ключи есть? Выбор — к фазе 3 | Илиан | 25.11 |
| 4 | Push: в Nod «не пушить без просьбы» (сейчас так), в общих правилах — «пушь сам». Оставить? | Илиан | 25.11 |
| 5 | Кристина в `setup-manual.md` п.9, но её нет в сценарии демо — нужна? (расхождение) | Илиан | 25.11 |

## Ручные шаги Илиана (по `product/setup-manual.md`)
| Шаг | К фазе |
|---|---|
| `sudo apt install bubblewrap socat` в WSL — без них песочница Claude Code не стартует (настройка уже в `.claude/settings.json`) | сейчас |
| Второй номер Telegram (не основной) | 3 |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` (my.telegram.org) → `backend/.env` | 3 |
| Вход `uv run --directory backend python -m nod.tg_login` (код из Telegram) | 3 |
| Ключ STT-провайдера → `backend/.env` | 3 |
| `NOD_CHAT_ALLOWLIST` | 3 |
| Ключ Anthropic → `ANTHROPIC_API_KEY` | 4 |
| Google Cloud: проект, Calendar API, OAuth consent, Desktop app → `backend/secrets/google_client.json`; затем `python -m nod.google_login` | 4 |
| Согласие людей из демо | до 6 |
| Submit Build на DoraHacks | 6 (29.11) |

## Технические (решаем сами по ходу)
| # | Вопрос | С |
|---|---|---|
| 6 | Глифы на железе: в симуляторе `✓ ✕ ʻ` пропадают, кириллица есть. На очках не проверено (очков нет) | 25.11 |
| 7 | Узбекский апостроф: проверить `ʼ` (U+02BC) и `'` в симуляторе | 25.11 |
| 8 | Форма конверта WS `{type, payload}` не записана в контракте — зафиксировать при ревью контракта (фаза 2) | 25.11 |
| 9 | Карточка `thinking` без gist/proposal/preview, а поля в `Card` обязательные — как заполнять? | 25.11 |
| 10 | `source: 'proactive'` нигде не описан (S4) | 25.11 |
| 11 | Кто и когда переводит в `expired`; 2 ч от `created_at` или от `pending`? | 25.11 |
| 12 | `hello.queue` — какие статусы (REST `/api/queue` — pending + thinking) | 25.11 |
| 13 | Порог S4 «голосовое без ответа», длительность DONE, TTL данных в БД — чисел нет | 25.11 |
| 14 | Long press может забрать ОС под меню — проверить в фазе 1, запасной путь — пункт `Command` | 25.11 |
| 15 | Пейринг: как выдаётся код, срок токена | 25.11 |
| 16 | `localhost:8787` в whitelist верно только для симулятора; на телефоне нужен LAN-адрес / HTTPS | 25.11 |

## Расхождения в документах
| # | Что | Где |
|---|---|---|
| Р1 | Бюджет полного экрана: «≈ 400–500» vs «≤ 400» | `product/glasses-ux.md` шапка vs §Бюджеты текста |
| Р2 | `chat_title` есть в Action, но не в `propose_reply`/`propose_send_link` — кто заполняет | `product/api-contract.md` vs `product/agent.md` §Инструменты |
| Р3 | `reminder.create` в контракте, но нет `propose_reminder` | там же |
| Р4 | Поля триажа: `needs_action, reason` vs `+ kind` (6 значений) | `product/architecture.md` §Потоки vs `product/agent.md` |
| Р5 | Восстановление после сна: «перечитать очередь при foreground» vs `hello` только при подключении vs localStorage | `product/architecture.md` §Инварианты п.5; `product/api-contract.md`; `product/glasses-ux.md` §OFFLINE |
| Р6 | S3 (правка голосом, `purpose: 'edit'`) есть в контракте и UX, нет в архитектуре | `product/api-contract.md`; `product/architecture.md` §S2 |
| Р7 | Отмена записи двойным тапом в LISTENING — в контракте нет сообщения отмены | `product/glasses-ux.md` §Жесты; `product/api-contract.md` |
| Р8 | Меню: в spec — Pause, Command, Clear queue; в plan/ux — ещё Resume и Refresh; у Refresh нет события в контракте | `product/spec.md` §3; `product/plan.md` §Фаза 1; `product/glasses-ux.md` |
| Р9 | Две карточки или одна составная «2 actions» для двух действий | `product/spec.md` §2 S2, §4, §7; `product/agent.md` (отдельные) |
| Р10 | Экран ожидания: `Nod · 0 waiting` vs `All clear` | `product/spec.md` §7 vs `product/demo-script.md`, `product/glasses-ux.md` §IDLE |
| Р11 | Язык и стек в spec как факт, в decisions — «⚠ подтвердить» | `product/spec.md` §5; `product/decisions.md` |
| Р12 | Режим 3 (инициатива): «если останется время» vs «вошло функцией» | `product/dossier.md` §3 vs §4 |
| Р13 | Симулятор: «для финальной приёмки — нет» vs «всё делаем и снимаем в симуляторе» | `sdk/even-hub-notes.md` §Симулятор vs `product/dossier.md` §5 |
| Р14 | `sim_smoke`: «double_click → появился диалог выхода»; в симуляторе 0.9.5 диалога нет — кадр гаснет и симулятор закрывается | `product/plan.md` §Фаза 0 vs замер 25.11 |
| Р15 | Версии: в заметках SDK 0.0.14 / симулятор 0.9.3, установлены 0.0.16 / 0.9.5 | `sdk/even-hub-notes.md` преамбула |
| Р16 | `setup-manual.md` ссылается на «выбор STT в decisions.md» — такой строки нет | `product/setup-manual.md` п.5 |
