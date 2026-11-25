# Числа Nod

Только из документов или замеров, со ссылкой и датой. Пути от `docs/`.

## Сроки (время Ташкента, UTC+5)
| Что | Значение | Источник |
|---|---|---|
| Сборка | 23–29.11.2026, онлайн | `product/hackathon.md` §Сроки |
| **Дедлайн сдачи** | **30.11.2026 00:59** (= 29.11 23:59 Дубай) | там же |
| Судейство | 30.11–1.12 | там же |
| Demo Day | 3.12.2026, 15:00–19:00, Дубай, можно удалённо | там же |
| Фазы | Ф0 25.11 · Ф1 25–26.11 · Ф2 26.11 · Ф3 26–27.11 · Ф4 27.11 · Ф5 28.11 · Ф6 29.11 | `product/plan.md` |
| Видео | ≤ 3:00 | `product/hackathon.md` §Что сдаём |
| Feature requests к API | до 5 | там же |

## Призы и критерии
| Что | Значение | Источник |
|---|---|---|
| Всего | $10 000 USDT на TON + до 10 пар G2 | `product/hackathon.md` §Призы |
| Grand Prize | $2 000 + 2 пары | там же |
| 1-е место трека (×4) | $1 250 + 1–2 пары | там же |
| 2-е место трека (×4) | $375 | там же |
| Best Telegram integration | $1 000 | там же |
| Community Partner Award | до $500 | там же |
| Веса | Польза в очках 30 · Read & write 25 · Техника 20 · UX экрана и голоса 15 · Бизнес и безопасность 10 (%) | `product/hackathon.md` §Как судят |
| Участники на 25.11 | 490+ хакеров, 63 сданных проекта | `product/hackathon.md` §Участники |

## Экран и SDK
| Что | Значение | Источник |
|---|---|---|
| Холст | 576×288, монохром зелёный, 16 уровней | `sdk/even-hub-notes.md` §Экран |
| Контейнеры на странице | ≤ 8 не-картиночных + 4 картинки; ровно один с вводом | там же |
| Текст | 1000 символов при create/rebuild, 2000 в `textContainerUpgrade`; полный экран ≈ 400–500 | там же |
| `textColor` | 0–4 (0 почти невидим) | там же |
| `containerName` | ≤ 16 символов | там же |
| Рамка | borderWidth 0–5, borderColor 0–15, borderRadius 0–10, padding 0–32 | там же |
| Список | ≤ 20 пунктов × 64 символа | там же |
| Картинка | ≤ 288×144, 4 бита; заливка полного ≈ 800 мс, не параллельно | там же |
| Контекстное меню (SDK) | ≤ 10 пунктов, `itemName` ≤ 32 байта UTF-8 (≤ 16 ASCII читаемо) | `sdk/even-hub-notes.md` §Контекстное меню |
| Контекстное меню (наш UX) | ≤ 5 пунктов по ≤ 16 символов | `product/glasses-ux.md` §Контекстное меню |
| События ввода | CLICK 0 (иногда `undefined`), SCROLL_TOP 1, SCROLL_BOTTOM 2, DOUBLE_CLICK 3, foreground 4/5, LONG_PRESS 9, LONG_PRESS_RELEASE 10 | `sdk/even-hub-notes.md` §Ввод |
| Микрофон | PCM 16 кГц s16le mono, 100 мс = 3200 байт на событие | `sdk/even-hub-notes.md` §Микрофон |
| app.json `name` | ≤ 20 символов | `sdk/even-hub-notes.md` §app.json |

## Карточка и экраны
| Что | Значение | Источник |
|---|---|---|
| from / gist / proposal / preview | ≤ 24 / ≤ 90 / ≤ 40 / ≤ 140 | `product/api-contract.md` §Сущности; `product/glasses-ux.md` §Бюджеты |
| Шаг агента | ≤ 32; на THINKING до 3 последних; «Still working…» через 15 с | `product/glasses-ux.md` §THINKING |
| Ошибка карточки | ≤ 40 | `product/api-contract.md` |
| Весь экран | ≤ 400 (в шапке ux — 400–500, см. расхождение) | `product/glasses-ux.md` §Бюджеты |
| DONE | ~1 с | `product/glasses-ux.md` §DONE |
| LISTENING | таймаут записи 20 с; индикатор ≤ 5 обновлений/с | `product/glasses-ux.md` §LISTENING |
| Pending → expired | 2 ч | `product/api-contract.md` §Идемпотентность |
| WS ping | каждые 15 с | `product/api-contract.md` §Клиент → сервер |

## Задержки и надёжность
| Что | Цель | Источник |
|---|---|---|
| Текст → карточка | ≤ 6 с | `product/spec.md` §8 |
| Голосовое 1 мин → карточка | ≤ 10 с (медиана на ноутбуке Илиана) | `product/spec.md` §8 |
| Демо-путь | live 3 прогона подряд; replay 10/10 | `product/spec.md` §8 |
| Таймауты | триаж 5 с, план 20 с (≤ 6 итераций), STT 15 с; 1 повтор | `product/agent.md` §Надёжность |
| Задержка «человеческой» отправки | 0.5–1.5 с | `product/plan.md` §Фаза 3 |
| Evals | 15–20 кейсов | `product/agent.md` §Оценка |
| Замеры (медианы) | — ещё не сделаны, пишутся в фазе 5 | `product/plan.md` §Фаза 5 |

## Порты и версии (замер 25.11.2026, WSL2)
| Что | Значение |
|---|---|
| Vite dev | 5173 |
| Бэкенд | 8787 (`NOD_PORT`, whitelist app.json) |
| Automation API симулятора | 9898 |
| Even Hub SDK | 0.0.16 (заметки: 0.0.14) |
| Симулятор | 0.9.5 (заметки: 0.9.3) |
| CLI `evenhub` | 0.2.0 |
| Симулятор 0.9.5: `[nod] ready` в консоли | ~2 с после старта |
| `POST /api/input` | `{"action":"double_click"}` → 200 `{"ok":true}`; неверное действие → 400 text/plain |
| `GET /api/console?since_id=N` | `since_id` исключающий; ответ `{"entries":[{id,level,message,ts}],"total":N}` |
| `double_click` на корне | кадр гаснет (alpha 0), процесс симулятора завершается сам |

## Плагин очков: константы кода (фаза 1, 25.11.2026)
Не из документов, а значения в коде — источник указан. При расхождении с `product/glasses-ux.md` — ⚠ ПОПРАВКА в этой таблице.
| Что | Значение | Источник |
|---|---|---|
| Таймаут записи (LISTENING) | 20 с | `glasses/src/config.ts` `TIMERS.recordMs` |
| «Still working…» на THINKING | 15 с | `config.ts` `TIMERS.thinkingSlowMs` |
| THINKING → FAILED по таймауту | 45 с | `config.ts` `TIMERS.thinkingTimeoutMs` |
| DONE | 1 с (1000 мс) | `config.ts` `TIMERS.doneMs` |
| FAILED | 2 с (2000 мс) | `config.ts` `TIMERS.failedMs` |
| Шаг tick-таймера | 200 мс | `config.ts` `TICK_MS` |
| Защита approve после смены карточки без жеста | 800 мс | `config.ts` `APPROVE_GUARD_MS` |
| Льгота FOREGROUND_EXIT после клика по меню | 500 мс | `config.ts` `MENU_BACKGROUND_GRACE_MS` |
| Высота строк карточки (meta / prop) | 36 px | `glasses/src/ui/screens/card.ts` (`h: 36`) |
| Уровень микрофона на LISTENING | `sqrt(level × 4)`, 5 ячеек | `glasses/src/ui/screens/listening.ts` `LEVEL_GAIN`; `copy.listening.level` |
| Лимит снимка очереди в localStorage | 64 КБ (65 536 байт) | `glasses/src/storage/store.ts` `MAX_SNAPSHOT_BYTES` |
| Тесты плагина | 279 зелёных | отчёт фазы 1, 25.11.2026 (замер) |
| Тесты бэкенда | 21 зелёный | отчёт фазы 1, 25.11.2026 (замер) |

## Фаза 2 (25.11.2026)
Значения в коде и замеры отчёта фазы 2. Ссылки на файлы — по коду фазы.
| Что | Значение | Источник |
|---|---|---|
| Тесты бэкенда | 89 зелёных (ruff, pyright чистые) | отчёт фазы 2, 25.11.2026 (замер) |
| Тесты плагина | 310 зелёных (typecheck, lint чистые) | отчёт фазы 2, 25.11.2026 (замер) |
| Пинг WS | 15 с | `glasses/src/config.ts` `TIMERS.pingMs` |
| Сторож полуоткрытого сокета | 2 × пинг (30 с) | решение фазы 2 (код сторожа не сверял построчно) |
| Переподключение (backoff) | 1–15 с | `glasses/src/config.ts` `TIMERS.reconnectBaseMs` / `reconnectMaxMs` |
| Опрос спаривания | 2 с | `glasses/src/config.ts` `TIMERS.pairPollMs` |
| TTL кода спаривания | 10 мин | `backend/nod/settings.py` `NOD_PAIR_CODE_TTL_MINUTES` |
| Срок «недавних» результатов в `hello.recent` | 10 мин (`NOD_RECENT_RESULT_MINUTES`) | `backend/nod/settings.py` |
| Живых кодов на адрес | 5 (`NOD_PAIR_MAX_LIVE_CODES`) | `backend/nod/settings.py` |
| Живых кодов всего | 50 (`NOD_PAIR_MAX_LIVE_CODES_TOTAL`), сверх — 503 | `backend/nod/settings.py` |
| Неудачных попыток спаривания | 5 (`NOD_PAIR_MAX_FAILS`) | `backend/nod/settings.py` |
| Живое спаривание в симуляторе | PAIRING → IDLE за 1,5 с (замер 25.11) | отчёт фазы 2 |

Имена переменных сверены по `settings.py` и `config.ts` (25.11). Сторож сокета — сверён: `glasses/src/api/live.ts:90`, `2 * NET.pingMs`.

⚠ «Речь → ~40–90 %» в комментарии `listening.ts` — оценка автора, не замер. Реальная кривая на речи не проверена (в симуляторе микрофон пустой).
