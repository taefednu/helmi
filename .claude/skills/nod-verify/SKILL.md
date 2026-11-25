---
name: nod-verify
description: Чек-лист проверки перед словом «готово» и как гонять симулятор Even Hub через automation API (скриншоты, ввод, консоль), сценарии бэкенда и демо-путь. Используй перед закрытием задачи или фазы.
---
# Проверка Nod

## Код
- glasses: `pnpm -C glasses typecheck && pnpm -C glasses lint && pnpm -C glasses test`
- backend: `uv run --directory backend ruff check . && uv run --directory backend pyright && uv run --directory backend pytest -q`

## Симулятор (automation API)
1. `pnpm -C glasses dev` (5173) в фоне.
2. `evenhub-simulator http://localhost:5173 --automation-port 9898` в фоне.
3. Ждать метку `[nod] ready` в `GET http://127.0.0.1:9898/api/console?since_id=N` (не sleep; минимум ~4 с после старта). Стартовые логи читать **до** `DELETE /api/console`.
4. Ввод: `POST /api/input {"action": "click|double_click|up|down|long_press|long_press_release|context_menu"}`. `context_menu` переключает меню — не слать дважды вслепую. `long_press` всегда парой с `long_press_release`. Симулятор 0.9.5: ответ `200 {"ok":true}`; `double_click` на корне гасит кадр и закрывает симулятор — такую проверку делать последней (`docs/kb/numbers.md`).
5. Скриншот: `GET /api/screenshot/glasses` — RGBA 576×288; «горит» = alpha > 0; яркость — в альфе. Не конвертировать в RGB.
6. Консоль приложения: ошибки, необработанные promise, упавшие fetch.
7. В конце убить процессы (у симулятора нет команды выключения).
Скрипты: `tools/sim_smoke.py` (старт + кадр + выход по двойному тапу), `tools/sim_flow.py` (демо-путь по шагам со скриншотами).

Симулятор ≠ железо: шрифт, серый, BLE-тайминги другие. Для раскладки и логики — да; для итоговой оценки читаемости — с оговоркой в отчёте.

## Бэкенд
`GET /api/health` → `POST /api/dev/inject` → WS `card.new` → `POST /api/cards/{id}/approve` → `card.done`; проверить по логу фейкового адаптера, что без approve отправок не было.

## Перед «готово»
- Демо-путь `spec.md` §7 не сломан.
- Пиши, что именно проверил и чем (команды, скриншоты). Не проверено — не «готово».
- В отчёте по каждой проверке — команда, код выхода, итоговая строка. Пропущенное, не запущенное или упавшее на окружении — не PASS.
- Новый тест должен краснеть без правки: сломай код, увидь красное, верни.
- Поиск хардкода — один раз на итоговом диффе фазы (глобальный скилл `task-hardcode-sweep` или греп), перед отчётом.
