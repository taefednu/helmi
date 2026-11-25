# Промпт настройки Nod (выполняется в Claude Code в корне этой папки)

Ты настраиваешь рабочую инфраструктуру монорепо **Nod** — Telegram-агента для умных очков Even G2 на хакатон Heads Up: Even Realities. **Дедлайн сдачи — 30.11.2026, 00:59 по Ташкенту**, поэтому настройка должна закончиться полностью рабочим окружением: все зависимости, CLI, симулятор, плагины, тесты зелёные — чтобы дальше только `/phase N`.

Сначала прочитай `CLAUDE.md` и `docs/README.md` целиком. Остальные документы в `docs/` целиком не читай: для поиска и выжимок используй субагента `scout` (Haiku), для кода — `implementer` (Sonnet), сам (Opus) планируешь, решаешь и проверяешь. Команды запускай сам, у меня ничего не спрашивай, кроме реальных развилок. В конце дай отчёт.

Продуктовый код здесь не пишешь, кроме каркаса фазы 0 из `docs/product/plan.md` (шаг 5). Экраны и бэкенд делаем потом командой `/phase N`.

## Жёсткие правила
- Правило хакатона: продукт пишется с нуля во время хакатона. Из моих репозиториев берём **только инструменты для агентов**: правила CLAUDE.md/AGENTS.md, скиллы, субагентов, хуки, slash-команды, настройки, конфиги линтеров и форматтеров, тестовые утилиты общего назначения. **Нельзя копировать продуктовый код**: компоненты, бизнес-логику, схемы БД, API. Сомневаешься — не копируй, запиши в отчёт.
- Секреты не копировать никогда: `.env*` (кроме `.env.example`), ключи, токены, `settings.local.json`, credentials, `*.session`.
- Мои репозитории только читаешь, ничего в них не меняешь.
- Уже лежащие здесь `CLAUDE.md`, `.claude/` (агенты, команды, скиллы, хуки), `docs/` — основа. Находки из моих репо **дополняют** их; правила Nod при конфликте главнее. Модели агентов не меняй: оркестратор Opus, код Sonnet, поиск Haiku, ревью Opus (редко), Fable — только по совету (скилл `nod-fable`).
- Я на Windows. Команды и скрипты — такие, что работают в моём шелле Claude Code (Git Bash / PowerShell). Пути не хардкодь.

## Шаг 1. Окружение — поставить всё
Проверь и поставь то, чего нет (версию каждого инструмента запиши для отчёта):
- Node ≥ 22, pnpm (через `corepack enable`), git, gh.
- `uv` (официальный установщик: Windows — `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, macOS/Linux — `curl -LsSf https://astral.sh/uv/install.sh | sh`), затем `uv python install 3.12`.
- `ffmpeg` (Windows — `winget install --id Gyan.FFmpeg -e`, macOS — `brew install ffmpeg`): конвертация голосовых и сборка демо-видео.
- Глобально: `npm install -g @evenrealities/evenhub-cli @evenrealities/evenhub-simulator`. Проверь `evenhub --version` и `evenhub-simulator --version` (на 25.11 актуальны CLI 0.2.0 и симулятор 0.9.3).
- Официальный плагин Claude Code для Even G2: `claude plugin marketplace add even-realities/everything-evenhub`, затем `claude plugin install everything-evenhub` (если CLI-подкоманд нет — скажи мне выполнить `/plugin marketplace add even-realities/everything-evenhub` и `/plugin install everything-evenhub` в сессии). Проверь `claude plugin list`.
- Если в моих репо найдутся полезные плагины Claude Code для этого стека (шаг 2) — поставь их тоже для `--scope user`.
- Проверь, что хуки запускаются: `node .claude/hooks/guard-hardcode.mjs < /dev/null`, `guard-invariants`, `guard-secrets`, `guard-bash` выходят с кодом 0 на пустом вводе.
Если что-то не ставится — не застревай: запиши в отчёт, что и почему, и что мне сделать руками.

## Шаг 2. Разведка моих репозиториев
Найди локальные копии (они свежее GitHub). Ищи и в домашней папке, и на дисках: `find ~ /d /c/Users -maxdepth 5 -type d \( -iname "Mentorium-Platform" -o -iname "looks" -o -iname "claude-skills" -o -iname "videostudio" \) -not -path "*/node_modules/*" 2>/dev/null`. Не нашёлся — `gh repo clone taefednu/<имя> /tmp/harvest/<имя>` (для looks — только если есть на GitHub).

Запусти `scout` параллельно, по одному на репо. Каждый возвращает список находок: путь → что это → одна строка пользы. Ищут: `CLAUDE.md`, `AGENTS.md`, `.claude/` (skills, agents, commands, hooks, settings.json), `.agents/`, `.codex/`, `.cursor/rules`, конфиги eslint/prettier/biome/tsconfig/ruff/pyright, тестовые хелперы, `docs/kb` как образец.

Приоритет источников:
1. **Mentorium-Platform** — главный: его `CLAUDE.md` хороший, его надо слить с нашим; харнесс, оркестрация агентов, воркфлоу план → реализация → ревью → верификация, субагенты, хуки, команды.
2. **looks** — мой самый свежий харнесс (Opus/Sonnet/Haiku, редкое ревью, Fable по совету, хуки «ноль хардкода», `/phase`, база знаний). Он отлично работает: бери всё, что там доработано по сравнению с этим пакетом (формулировки агентов, улучшения хуков, команды, скиллы workflow/kb/fable/verify). Всё про DOOH, экраны looks, React-моушн и моки looks — пропускай.
3. **claude-skills** — библиотека скиллов: бери то, что подходит под TypeScript + Vite, Python + FastAPI + asyncio, LLM-вызовы и evals, тестирование, git-дисциплину, написание README/питча.
4. **videostudio** — только то, что поможет собрать демо-видео хакатона (ffmpeg, титры, тайминги, озвучка, субтитры). Анимации персонажей и YouTube-специфику пропускай.

Для каждой находки реши сам: **берём / адаптируем / пропускаем**. Берём только то, что реально пригодится Nod:
- помогает писать TypeScript (Vite, строгие типы, Vitest) и Python (FastAPI, async, pytest, ruff, pyright);
- помогает с LLM-агентами: tool use, структурированный вывод, промпты, кэширование, evals;
- помогает проверять работу: тесты, typecheck, ревью, верификация, честность о готовности;
- дисциплина агента: планирование, атомарные коммиты, экономия токенов, работа с базой знаний;
- помогает сдать хакатон: README, питч, видео.
Всё про продуктовую логику Mentorium (ученики, менторы, оплаты, админка) и looks (экраны, DOOH) — пропускай.

## Шаг 3. Слияние харнесса
- **CLAUDE.md.** Возьми CLAUDE.md из Mentorium-Platform (и доработки из CLAUDE.md looks, если они общие). Перенеси в наш `CLAUDE.md` на место комментария `<!-- MERGE … -->` общие правила, прошедшие отбор (дисциплина, стиль кода, проверки, git, общение со мной). Дубли и всё продуктовое — выкинь. Правила Nod главнее при конфликте. Итоговый `CLAUDE.md` — не длиннее ~200 строк, без воды; детали — в скиллы. Создай `AGENTS.md` с тем же смыслом (для Codex), коротко.
- **Скиллы, агенты, команды, хуки.** Положи взятое в `.claude/`. Если находка пересекается с нашим (например, workflow-скилл из looks и наш `nod-workflow`) — слей в наш файл, а не заводи второй. Не сломай наши хуки `guard-bash`, `guard-secrets`, `guard-invariants`, `guard-hardcode`, `on-stop`; хуки не должны блокировать работу дольше 30–45 с.
- Скиллы официального плагина `everything-evenhub` не копируй — они ставятся плагином. В наших скиллах ссылайся на них по имени.

## Шаг 4. База знаний `docs/kb/`
Запусти `scout` параллельно по документам из `docs/README.md`. Сам собери:
- `INDEX.md` — карта: тема → файл → раздел (заголовки), чтобы агенты находили нужное за один шаг;
- `glossary.md` — термины одной строкой со ссылкой: карточка, approve/skip, read/propose-инструменты, executor, триаж, allowlist, demo path, mock/live/replay, контейнер, isEventCapture, textContainerUpgrade, rebuild, контекстное меню, automation API, `.ehpk`, Even Hub, R1, Dictator и т.д.;
- `decisions.md` — все решения с датами из `docs/product/decisions.md` и документов: дата — решение — почему — кто;
- `numbers.md` — ключевые числа со ссылками: сроки и дедлайн, призы, веса критериев, лимиты экрана и SDK (576×288, 8+4 контейнера, 1000/2000 символов, меню 10×32 байта, PCM 16 кГц / 3200 байт на 100 мс), бюджеты текста, целевые задержки из `spec.md` §8;
- `open-questions.md` — открытые вопросы с датой: кириллица и значки на очках, выбор STT, стек подтвердить у меня, интерфейс на английском подтвердить, ключи и второй номер (что от меня и к какой фазе);
- `log.md` — первая запись «настройка харнесса»; `qa.md` — шаблон отчёта проверки; `submission.md` — заготовка описания для DoraHacks (заполним в фазе 6).
Расхождения между документами не исправляй в источниках, а перечисли в `open-questions.md` с пометкой «расхождение».

## Шаг 5. Монорепо и каркас (фаза 0 из `docs/product/plan.md`)
Через `implementer`, по `docs/product/plan.md` §Фаза 0, `docs/product/architecture.md`, `docs/sdk/even-hub-notes.md`:
- Корень: pnpm workspace (`pnpm-workspace.yaml` с `glasses`), корневой `package.json` со скриптами `dev`, `sim`, `typecheck`, `lint`, `test`, `test:backend`, `smoke` (проксируют в `glasses`/`backend`/`tools`).
- `glasses/`: `npx degit even-realities/evenhub-templates/asr glasses` (если шаблон не собирается на текущем SDK — `minimal`, запиши почему), `pnpm install`, SDK последней версии; `app.json` по образцу из `even-hub-notes.md`; TS strict + `noUncheckedIndexedAccess`; ESLint + Prettier + Vitest; `src/config.ts` (zod: `mode`, `apiUrl`, `wsUrl`, `demoNow`), `src/copy.ts`, `src/lib/clock.ts`, пустые папки `api/ ui/ state/ input/ audio/ mocks/` с README-заглушками; `main.ts` пишет `[nod] ready` в консоль после старта; `vite.config.ts` с `server.host: true`. `glasses/.env.local` из корневого `.env.example`.
- `backend/`: `uv init` → Python 3.12, зависимости: `fastapi`, `uvicorn[standard]`, `telethon`, `anthropic`, `httpx`, `pydantic`, `pydantic-settings`, `sqlmodel`, `aiosqlite`, `google-api-python-client`, `google-auth-oauthlib`, `python-ulid`; dev: `pytest`, `pytest-asyncio`, `ruff`, `pyright`. Пакет `nod/` с `app.py` (`/api/health`), `settings.py` (все переменные из `.env.example`), пустыми модулями `gateway`, `queue`, `executor`, `ingest`, `stt`, `agent/`, `adapters/`, `schemas.py`. `pytest` с одним тестом health. `backend/.env` из `.env.example` (ключи пустые).
- `tools/`: `uv`-проект с `pillow` и `httpx`; `sim_smoke.py` по `even-hub-notes.md` §Симулятор (старт симулятора с `--automation-port 9898`, ждать `[nod] ready`, скриншот, кадр не пустой по alpha, double_click → кадр изменился), кроссплатформенно (Windows!). Заглушка `sim_flow.py`.
- `docs/product/fixtures/*.json` — `card.json`, `status.json`, `ws-events.json` по `api-contract.md`; тест в glasses (zod-схемы в `api/types.ts`) и в backend (Pydantic в `schemas.py`), что фикстуры валидны.
- **Проверка глифов**: временный экран со строками из `plan.md` §Фаза 0 → скриншот через automation API → вывод в `docs/kb/decisions.md` (что рендерится в симуляторе) и пометка, что на железе не проверено. Временный экран после проверки убрать.
- Запусти симулятор вживую: `pnpm -C glasses dev` + `evenhub-simulator http://localhost:5173` — окно должно открыться с экраном. Сохрани скриншот `glasses/e2e/__screens__/phase0.png`.
Хуки должны проходить на всех созданных файлах. Если срабатывают ложно — поправь регулярку в хуке и запиши почему.

## Шаг 6. Проверка и git
- `pnpm typecheck && pnpm lint && pnpm test && pnpm test:backend && pnpm smoke` — зелёные.
- `git init`, атомарные коммиты по шагам: `chore: agent harness`, `docs: knowledge base`, `chore(glasses): scaffold from evenhub template`, `chore(backend): scaffold fastapi + deps`, `chore(tools): simulator smoke`, `test: contract fixtures` и т.п. Тег `phase-0`. Не пушить.
- Проверь `git status` и `.gitignore`: ни `.env`, ни `*.session`, ни `secrets/` не попадают в индекс.

## Шаг 7. Отчёт мне (коротко, по-русски, таблицами)
1. Что установлено и версии (Node, pnpm, uv, Python, ffmpeg, evenhub CLI, симулятор, SDK, плагин everything-evenhub, прочие плагины).
2. Таблица находок из моих репо: файл → берём / адаптировали / пропустили → почему (одна строка на находку).
3. Итоговый состав харнесса: агенты (с моделями), скиллы, команды, хуки.
4. База знаний: что заполнено, сколько решений, чисел, открытых вопросов; найденные расхождения.
5. Каркас: что работает, что проверено, скриншот симулятора, **итог проверки кириллицы и значков**.
6. Что не получилось и что мне сделать руками (ключи и аккаунты — по `docs/product/setup-manual.md`, с указанием, к какой фазе нужно).
7. Напомни: **перезапустить Claude Code** в этой папке, чтобы подхватились новые агенты, скиллы и хуки, затем `/phase 1`. И нужен ли где-то Fable.
