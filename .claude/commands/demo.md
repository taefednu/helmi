---
description: Прогнать демо-путь в replay N раз и собрать материалы для видео
argument-hint: [сколько прогонов, по умолчанию 3]
---
Прогони демо-путь `docs/product/spec.md` §7 в режиме `replay` ${ARGUMENTS:-3} раз через `verifier` (бэкенд `NOD_MODE=replay`, плагин `VITE_NOD_MODE=replay`, сценарий `tools/replay/demo.jsonl`). Каждый прогон — скриншоты всех шагов в `glasses/e2e/__screens__/demo-<n>-<шаг>.png`. Итог: сколько прогонов прошло, где расходится с `docs/product/demo-script.md`, что поправить перед съёмкой. Если сценария replay ещё нет — скажи, в какой фазе он появится.
