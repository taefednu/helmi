# INDEX — карта базы знаний Nod

Тема → файл → раздел. Пути от `docs/`. Заголовки на 25.11.2026; сверяй `grep -n '^#' <файл>`. Выжимка не главнее источника; порядок истины — `docs/README.md`.

| Тема | Файл | Раздел |
|---|---|---|
| Сроки, дедлайн, Demo Day | `product/hackathon.md` | §Сроки |
| Что сдаём (видео, README, feature requests) | `product/hackathon.md` | §Что сдаём (обязательно) |
| Правила хакатона, «с нуля» | `product/hackathon.md` | §Правила |
| Треки, призы, веса критериев | `product/hackathon.md` | §Треки и где Nod · §Призы · §Как судят |
| Ограничения платформы (кратко) | `product/hackathon.md` | §Ограничения платформы из правил |
| Главный инвариант (approve-before-send) | `product/spec.md` | §0 |
| Сценарии S1–S4 | `product/spec.md` | §2 |
| Объём MVP / не делаем | `product/spec.md` | §3 |
| Карточка (что видит пользователь) | `product/spec.md` | §4 |
| Язык интерфейса и ответов | `product/spec.md` | §5 |
| Чаты, политика чатов, приватность | `product/spec.md` | §6 |
| **Демо-путь** (не ломать) | `product/spec.md` | §7 |
| Критерии готовности MVP, задержки | `product/spec.md` | §8 |
| Экраны: карта, IDLE, CARD, LISTENING, THINKING, DONE, OFFLINE, PAIRING | `product/glasses-ux.md` | одноимённые §§ |
| Контекстное меню, жесты | `product/glasses-ux.md` | §Контекстное меню · §Жесты: сводка |
| Бюджеты текста | `product/glasses-ux.md` | §Бюджеты текста |
| Контракт: сущности Card/Action/Status | `product/api-contract.md` | §Сущности |
| WS-события в обе стороны | `product/api-contract.md` | §Сервер → клиент · §Клиент → сервер |
| REST | `product/api-contract.md` | §REST |
| Идемпотентность, expired | `product/api-contract.md` | §Идемпотентность и гонки |
| Фикстуры контракта | `product/fixtures/` | `card.json`, `status.json`, `ws-events.json` |
| Компоненты, монорепо | `product/architecture.md` | §Компоненты · §Монорепо |
| Потоки S1/S2, режимы mock/live/replay | `product/architecture.md` | §Потоки данных |
| Инварианты кода | `product/architecture.md` | §Инварианты |
| Модели Claude | `product/architecture.md` | §Модели |
| STT | `product/architecture.md` | §Распознавание речи (STT) |
| Telegram (Telethon), Google Calendar | `product/architecture.md` | §Telegram · §Google Calendar |
| Привязка очков к бэкенду | `product/architecture.md` | §Привязка очков к бэкенду |
| Агент: триаж + план, инструменты | `product/agent.md` | §Два вызова на входящее · §Инструменты |
| Системный промпт, стиль пользователя | `product/agent.md` | §Системный промпт · §Стиль пользователя |
| Голосовые команды (S2), шаги в очки | `product/agent.md` | §Команды голосом · §Шаги агента в очки |
| Надёжность (таймауты, replay), evals | `product/agent.md` | §Надёжность · §Оценка качества |
| План по фазам 0–6 | `product/plan.md` | §Фаза N |
| Сценарий видео | `product/demo-script.md` | таблица сцен |
| Что Илиан делает руками | `product/setup-manual.md` | таблица (по фазам — `kb/open-questions.md`) |
| Журнал решений (источник) | `product/decisions.md` | таблица |
| Проблема, питч, история идей, риски | `product/dossier.md` | §1–§6 |
| Кто Илиан, как общаться | `product/project-context.md` | §Общение · §Ценности |
| SDK: экран, контейнеры, лимиты | `sdk/even-hub-notes.md` | §Экран |
| SDK: жизненный цикл, rebuild/upgrade, выход | `sdk/even-hub-notes.md` | §Жизненный цикл страницы |
| SDK: ввод, меню, микрофон | `sdk/even-hub-notes.md` | §Ввод · §Контекстное меню · §Микрофон |
| SDK: сеть, фон и сон | `sdk/even-hub-notes.md` | §Сеть · §Фон и сон |
| app.json, упаковка .ehpk | `sdk/even-hub-notes.md` | §app.json |
| Симулятор и automation API | `sdk/even-hub-notes.md` | §Симулятор (+ факты 0.9.5 в `kb/numbers.md`) |
| Отзывы о G2 | `research/g2-reviews.md` | §Сводка · §Вывод для Nod |
| Telegram Dictator (контекст питча) | `research/telegram-dictator.md` | §Как используем |

## Выжимки `kb/`
| Файл | Что |
|---|---|
| `glossary.md` | термины одной строкой |
| `decisions.md` | решения: дата — решение — почему — кто |
| `numbers.md` | числа со ссылками |
| `open-questions.md` | открытые вопросы, расхождения документов, ручные шаги Илиана по фазам |
| `log.md` | журнал фаз |
| `qa.md` | отчёты проверок |
| `submission.md` | заготовка описания для DoraHacks |
| `fable/` | брифы для Fable |
