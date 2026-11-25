# База знаний Nod

Порядок истины при конфликте: `product/hackathon.md` (правила хакатона) → `product/spec.md` (поведение продукта) → `product/api-contract.md` (формат) → `product/architecture.md`, `product/agent.md`, `product/glasses-ux.md` → `product/decisions.md` (журнал) → `kb/` (выжимки, никогда не главнее источника). SDK: прав `*.d.ts` пакета, потом `sdk/even-hub-notes.md`.

| Файл / папка | Что | Когда читать |
|---|---|---|
| `product/project-context.md` | Кто Илиан, как с ним работать | всегда |
| `product/hackathon.md` | Сроки, правила, треки, призы, критерии, что сдавать | планирование, README, сдача |
| `product/dossier.md` | Проблема, позиционирование, питч, история идей, риски | продуктовые решения, питч |
| `product/spec.md` | Сценарии MVP, объём, карточка, язык, приватность, **демо-путь**, критерии готовности | любая продуктовая задача |
| `product/glasses-ux.md` | Экраны очков, раскладка контейнеров, жесты, меню, бюджеты текста | фронт (glasses/) |
| `product/api-contract.md` | Контракт плагин ↔ бэкенд (WS, REST, типы) | обе стороны |
| `product/architecture.md` | Компоненты, стек, потоки, режимы mock/live/replay, инварианты, модели, STT, Telegram, Calendar | бэкенд, интеграции |
| `product/agent.md` | Триаж, инструменты, промпт, стиль, шаги, надёжность, evals | агент |
| `product/plan.md` | Фазы 0–6 по дням с критериями готовности | `/phase N` |
| `product/demo-script.md` | Сценарий видео ≤ 3 мин | фаза 6 |
| `product/setup-manual.md` | Что Илиан делает руками (ключи, Telegram, Google) | когда нужен ключ/вход |
| `product/decisions.md` | Журнал решений | почему что решили |
| `sdk/even-hub-notes.md` | Выжимка SDK Even Hub: экран, ввод, меню, микрофон, сеть, фон, app.json, симулятор и его automation API | любая работа с glasses/ |
| `research/g2-reviews.md` | Что пишут про G2, боли владельцев | питч, приоритеты |
| `research/telegram-dictator.md` | Утечка агента Telegram Dictator | питч |
| `kb/` | Выжимки: INDEX, glossary, decisions, numbers, open-questions, log, qa (заполняет SETUP_PROMPT, дальше `kb-keeper`) | быстрый контекст |
