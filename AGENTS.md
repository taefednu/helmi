# AGENTS.md — Nod (для Codex и других агентов)

Полные правила — `CLAUDE.md`; при конфликте он главнее. Здесь коротко.

**Проект.** Nod — Telegram-агент для очков Even G2, хакатон Heads Up: Even Realities, сдача 30.11.2026 00:59 (Ташкент). Агент только **предлагает** действия, пользователь подтверждает тапом.

**Монорепо.** `glasses/` — плагин Even Hub (Vite, TS strict + `noUncheckedIndexedAccess`). `backend/` — Python 3.12, uv, FastAPI, Telethon, anthropic, SQLite. `tools/` — смоук симулятора и replay. `docs/` — база знаний, карта `docs/README.md`.

**Источники истины.** `docs/product/hackathon.md` → `spec.md` → `api-contract.md` → `architecture.md` / `agent.md` / `glasses-ux.md` → `decisions.md` → `docs/kb/`. По SDK — `*.d.ts` пакета.

**Жёстко.**
- Запись во внешний мир (Telegram, календарь) — только `backend/nod/executor.py` и только для карточки `approved`. У агента только `read_*` и `propose_*`.
- Ноль хардкода: строки очков — `glasses/src/copy.ts`; настройки — `glasses/src/config.ts` и `backend/nod/settings.py`; сеть плагина — `glasses/src/api/`.
- Секреты (`backend/.env`, `*.session`, `backend/secrets/`) не читать, не выводить, не коммитить. Тексты переписки и аудио — не в логи.
- Без `any`; ruff + pyright чистые.

**Проверка перед «готово».**
- `pnpm -C glasses typecheck && pnpm -C glasses lint && pnpm -C glasses test`
- `uv run --directory backend ruff check . && uv run --directory backend pyright && uv run --directory backend pytest -q`
- Пропущенное или упавшее на окружении — не PASS. Новый тест должен краснеть без правки.

**Git.** Conventional commits по-английски с областью (`feat(backend/executor): …`). `git add` только своих путей, не `-A`. Push обычный (без force) — сам, только после зелёных проверок; remote настраивает Илиан.
