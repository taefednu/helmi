# Журнал Nod

Свежие записи сверху. Одна запись на фазу: что сделано, коммиты, тег, что осталось.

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
