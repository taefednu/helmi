# Фикстуры контракта

JSON-примеры по `docs/product/api-contract.md` v1. Тесты: `glasses` (zod в `src/api/types.ts`) и `backend` (Pydantic в `nod/schemas.py`) валидируют каждую фикстуру — так типы двух сторон не расходятся.

- `card.json` — `Card` (pending, два действия, `has_photo`, `parts: 3`).
- `status.json` — `Status`.
- `ws-events.json` — массив конвертов `{ type, payload }`: все события сервер→клиент, затем клиент→сервер (кроме бинарного PCM-кадра). Форма конверта `{type, payload}` зафиксирована в контракте v1.
- `card-catch-up.json` — `Card` с `source: catch_up` (Resume после паузы, без действий).
- `item.json` — `Item[]` (v2, S6/S7): needs_you, waiting, done. Валидируют `glasses` и бэкенд.
- `card-thinking.json` — `Card` в статусе `thinking` (пустые gist/proposal/preview, `actions: []`).
- `rest.json` — тела REST: `pair_start`, `pair_confirm_request`, `pair_waiting`, `pair_paired`, `decide_request` (`{version}` для approve/skip/undo), `stale_response` (тело 409 — текущая `Card`).
- `agent-tiles.json` — `AgentTile[]` (v2 CP2, плитки S1): inbox, errands, один на паузе.
- `receipt.json` — `Receipt` (v2 CP2, чек S8).
