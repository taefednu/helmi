---
description: Полная проверка — типы, линтеры, тесты обоих стеков, смоук симулятора, демо-путь
---
1. `pnpm -C glasses typecheck && pnpm -C glasses lint && pnpm -C glasses test`
2. `uv run --directory backend ruff check . && uv run --directory backend pyright && uv run --directory backend pytest -q`
3. `verifier`: `tools/sim_smoke.py`, затем демо-путь (`spec.md` §7) в самом «живом» доступном режиме (live → replay → mock).
Итог Илиану — таблица «проверка → результат → где».
