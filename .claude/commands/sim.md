---
description: Поднять dev-сервер плагина и симулятор Even Hub (с automation API) и показать экран
argument-hint: [mock|live|replay]
---
Режим: ${ARGUMENTS:-mock}.
1. Если режим не `mock` — проверь `GET http://localhost:8787/api/health`; если бэкенд не запущен, подними `uv run --directory backend uvicorn nod.app:app --port 8787` в фоне с `NOD_MODE` = режим.
2. `VITE_NOD_MODE=<режим> pnpm -C glasses dev` в фоне, дождись порта 5173.
3. `evenhub-simulator http://localhost:5173 --automation-port 9898` в фоне, дождись `[nod] ready` в `GET http://127.0.0.1:9898/api/console`.
4. Сними `GET /api/screenshot/glasses` в `glasses/e2e/__screens__/sim-now.png` и покажи Илиану, что на экране. Скажи, как остановить (какие процессы убить).
