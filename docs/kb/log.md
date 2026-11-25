# Журнал Nod

Свежие записи сверху. Одна запись на фазу: что сделано, коммиты, тег, что осталось.

## 25.11.2026 — Фаза 2 (в работе)
- Авария git: после падения прошлой сессии `main` указывал на коммит `c885b04` с пустыми объектами (17 пустых файлов в `.git/objects`), `git log` падал «bad object HEAD». Починка: бэкап `.git` в tar, пустые объекты вынесены, `main` → `afba333` (последний целый коммит из reflog), индекс пересобран `git reset` (без `--hard`). `git fsck` чистый. Содержимое потерянного коммита уцелело в рабочем дереве и перекоммичено.
- T1 контракт v1: `54f6925` (обе стороны, фикстуры `card-thinking.json`, `rest.json`); pytest 37, vitest 282, typecheck/lint/ruff/pyright чистые.
- T3 исполнитель: `afba333`.
- В работе: T2 очередь (`queue.py`, `db.py`), T4 живой клиент (`glasses/src/api/live.ts`) — параллельно. Дальше T5 шлюз (заодно убрать `pairing_code` из settings, срок кода спаривания — настройка), T6 replay, T7 сквозная, verifier, reviewer, kb, тег `phase-2`.
- Remote не настроен: единственная копия истории — локальная.

## 25.11.2026 — Фаза 1: экраны очков на моках
- Сделано: конечный автомат состояний (`glasses/src/state/`), движок страниц и 8 экранов (IDLE, CARD, LISTENING, THINKING, DONE, FAILED, OFFLINE, PAIRING), меню (`ui/menu.ts`), copy и бюджеты длины с отсевом эмодзи и глифов (`copy.ts`, `lib/budget.ts`), mock API и `mocks/seed.ts` с разными отправителями, снимок очереди в `storage/store.ts`, нормализация ввода (`input/normalize.ts`), микрофон (`audio/mic.ts`), сборка в `app.ts`, режим `?preview=` для снимков (только mock), `tools/sim_flow.py`.
- Ревью Opus: 1 блокер и 7 важных замечаний, все исправлены тестами «красный → зелёный»:
  - блокер: правка голосом могла одобрить устаревший текст карточки (см. open-questions #18);
  - THINKING зависал: теперь выход по таймауту 45 с;
  - сбой `decide` и сбой микрофона → экран FAILED;
  - approve не проходит 800 мс после смены карточки без жеста;
  - FOREGROUND_EXIT отменяет запись микрофона, но в течение 500 мс после клика по меню его игнорируем;
  - двойной тап на OFFLINE и PAIRING закрывает приложение;
  - снимок хранит только pending-карточки, восстановленные показываются только до `hello`;
  - таймеры вынесены в `config.ts`.
- Проверки: glasses — 279 тестов; backend — 21; typecheck, lint, ruff, pyright чистые; `sim_flow` зелёный (включая длинное нажатие, меню Pause/Resume/Refresh, OFFLINE, 6 снимков preview); консоль без ошибок и предупреждений; smoke зелёный.
- Automation API: кроме up/down/click/double_click/long_press/long_press_release, принимает `context_menu` (проверено пробой; в скилл-доке только 4 действия).
- Харнесс: правила `ask` для команд убраны (в bypass-режиме всё равно спрашивали); `UV_CACHE_DIR` — внутри проекта.
- Не проверено: ничего на реальных очках; реальная кривая микрофона на речи (в симуляторе микрофон пустой). Путь «меню → Command → tap to send» прогнан в `sim_flow` (кадры 32–36).
- История: коммит `cfa97c6` подписан как «shared client and state event interfaces», а внутри — mock API и seed (агент взял чужой файл сообщения из общего `$TMPDIR`). Историю не переписывали; файлы сообщений теперь уникальные (`mktemp`).
- Осталось для фазы 2: open-questions #17–#21. Тег: `phase-1` (ставит оркестратор после коммитов).

## 25.11.2026 — Фаза 0, решения Илиана и закрытие расхождений
- Окружение: обёртка `~/.local/bin/evenhub-simulator` и `~/.local/opt/webkit` (+ `webkit-debs`, `wk41`) удалены, симулятор работает на системной `libwebkit2gtk-4.1-0`. Песочница проверена (PID namespace, `.env` замаскирован, запись вне проекта и сеть вне allowlist закрыты), `failIfUnavailable: true`, `UV_CACHE_DIR=.uv-cache`.
- `pnpm smoke` зелёный: `OK: ready, frame lit (902 px), changed after double_click, simulator alive`. Новая проверка «процесс жив» краснеет, если убить нативный процесс симулятора.
- Push: обычный — сам после зелёных проверок; `guard-bash` пропускает только `git push [-u] [origin [ref]]` (пять раундов замечаний security review, пробы 31+12+4). Remote не настроен.
- Документы: ⚠ со стека и языка сняты, Р1–Р16 закрыты (таблица — `decisions.md` §Расхождения), STT-домен в allowlist песочницы — `open-questions.md` #3.
- Проверки в песочнице: glasses typecheck/lint/test, backend ruff/pyright/pytest (19), tools ruff — зелёные.
- Осталось: #5 (Кристина в демо?) — Илиану; `audio.cancel` — к ревью контракта фазы 2; `'` в шрифте очков — скриншот в фазе 1. Дальше `/phase 1`.

## 25.11.2026 — Фаза 0, доводка харнесса по проверке безопасности
- `guard-bash`: закрыты обходы чтения `.env` (`<.env`, `{.env,}`) и вывода окружения (`env | grep`, `sudo env`, `export -p`, `declare -x`, `set`, `/proc/*/environ`, `find` с удалением/exec); проба 50/50. Хук — страховка от ошибок агента, не граница безопасности.
- По решению Илиана защита секретов перенесена в `.claude/settings.json`: deny `Read` на секреты + `sandbox.enabled` (распространяет запреты на Bash), сеть песочницы — реестры, GitHub, api.anthropic.com. Широкие разрешения сужены (голые интерпретаторы, `find`, `curl`, `git branch`); команды вне песочницы — через `ask`.
- Коммиты: `fix(harness)` ×4, `chore(harness)` ×2; тег `phase-0` перенесён на последний. Ничего не запушено, remote не настроен.
- Осталось (следующая сессия): Илиан поставил `libwebkit2gtk-4.1-0`, `bubblewrap`, `socat` и создал `.env` — удалить обёртку `~/.local/bin/evenhub-simulator` и `~/.local/opt/webkit`, проверить системный симулятор и песочницу, `pnpm smoke`, затем `failIfUnavailable: true`. Решения Илиана по ⚠ и расхождениям — внести в `decisions.md`/`open-questions.md`. Потом `/phase 1`.

## 25.11.2026 — Фаза 0: настройка харнесса и каркас
- Окружение: Node 22.23, pnpm 10.28, uv 0.11, Python 3.12, ffmpeg 6.1, `evenhub` 0.2.0, `evenhub-simulator` 0.9.5, плагин `everything-evenhub`. Работа шла в WSL2 (не в Windows): симулятору не хватало `libwebkit2gtk-4.1` без sudo — распакована локально в `~/.local/opt/webkit`, обёртка `~/.local/bin/evenhub-simulator`.
- Харнесс: слиты общие правила из Mentorium-Platform и looks в `CLAUDE.md`, `AGENTS.md`; хуки `guard-commit` (новый), правки `guard-bash`, `guard-hardcode`; скилл `diagnosing-bugs`; агенты с явными ID моделей и форматом отчёта.
- База знаний: INDEX, glossary, decisions, numbers, open-questions (16 расхождений), qa, submission.
- Каркас: pnpm workspace, `glasses/` (SDK 0.0.16, zod-конфиг, copy, clock, типы контракта), `backend/` (FastAPI `/api/health`, settings, schemas), `tools/sim_smoke.py`, фикстуры контракта. Проверки зелёные, смоук симулятора зелёный.
- Проверка глифов: кириллица есть; `✓ ✕ ʻ` пропадают (симулятор). Итог — `decisions.md` §Фаза 0.
- Тег: `phase-0`. Не сделано: `glasses/.env.local` и `backend/.env` (создаёт Илиан, см. отчёт), на железе ничего не проверено.
