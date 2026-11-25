# QA — отчёты проверок

Свежие сверху. Устаревшая запись не правится: сверху шапка «**Устарело (дата)**: …».

## Шаблон
```
## <дата> — <что проверяли> (фаза N, режим mock|live|replay)
Кто: verifier / оркестратор. Коммит: <sha>.
| Проверка | Команда / шаг | Код выхода / итог | Где (скриншот, лог) |
|---|---|---|---|
| typecheck/lint/test glasses | pnpm typecheck && pnpm lint && pnpm test | 0 | — |
| backend | ruff · pyright · pytest | 0 · 0 errors · N passed | — |
| смоук симулятора | pnpm smoke | 0, «OK: …» | tools/out/ |
| экран X | шаги ввода | ок / нет | glasses/e2e/__screens__/x.png |
| демо-путь spec §7 | шаги 1–5 | ок / нет | — |
Не проверено (и почему): …
Расхождения: …
```

## 25.11.2026 — Фаза 0, каркас (mock)
Кто: оркестратор. Среда: WSL2, симулятор 0.9.5.
| Проверка | Команда / шаг | Итог | Где |
|---|---|---|---|
| glasses | `pnpm typecheck && pnpm lint && pnpm test` | 0; vitest 4 passed | — |
| backend | `ruff check` · `pyright` · `pytest -q` | 0 · 0 errors · 19 passed | — |
| смоук | `pnpm smoke` (dev-сервер запущен) | 0, «OK: ready, frame lit (902 px), changed after double_click» | `tools/out/` |
| экран корня | скриншот automation API | «Nod / Your agent does the work. You just nod.» | `glasses/e2e/__screens__/phase0.png` |
| глифы | временный экран, скриншот | кириллица ок; `✓ ✕ ʻ` пропадают | отчёт настройки |
| хуки | синтетический PostToolUse на 34 файла × 3 хука; guard-bash 16 кейсов | 0 нарушений; 16/16 | — |
Не проверено: железо G2; Windows-путь `sim_smoke.py` (`taskkill`); демо-путь (экранов ещё нет).
