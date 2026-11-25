# Фикстуры контракта

JSON-примеры по `docs/product/api-contract.md` v0. Тесты: `glasses` (zod в `src/api/types.ts`) и `backend` (Pydantic в `nod/schemas.py`) валидируют каждую фикстуру — так типы двух сторон не расходятся.

- `card.json` — `Card` (pending, два действия).
- `status.json` — `Status`.
- `ws-events.json` — массив конвертов `{ type, payload }`: все события сервер→клиент, затем клиент→сервер (кроме бинарного PCM-кадра). Форма конверта `{type, payload}` — предположение фазы 0, в контракте не зафиксирована.
