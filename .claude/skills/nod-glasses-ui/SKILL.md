---
name: nod-glasses-ui
description: Как делать экраны Nod на Even G2 — движок экранов, контейнеры, бюджеты текста, жесты, меню, микрофон, сон WebView, частые ошибки SDK. Используй для любой задачи в glasses/.
---
# Экраны очков Nod

Сначала: `docs/product/glasses-ux.md` (экраны и раскладка), `docs/sdk/even-hub-notes.md` (ограничения), `*.d.ts` SDK (сигнатуры). Для деталей SDK зови скиллы плагина `everything-evenhub`: `glasses-ui`, `handle-input`, `device-features`, `font-measurement`, `background-state`, `sdk-reference`.

## Устройство glasses/src
- `config.ts` — единственное чтение `import.meta.env` (zod): `mode` (`mock|live|replay`), `apiUrl`, `wsUrl`, `demoNow`.
- `copy.ts` — все строки интерфейса и функции обрезки по бюджетам.
- `lib/clock.ts` — время (в mock — `config.demoNow`).
- `api/` — `types.ts` (контракт), `live.ts` (WS + REST, переподключение), `mock.ts` (тот же интерфейс, данные из `mocks/seed.ts`).
- `ui/` — движок: экраны описаны данными в `ui/screens/<name>.ts` (контейнеры, координаты, ID, какой ловит ввод, меню); `ui/render.ts` решает create / rebuild / textContainerUpgrade.
- `state/` — машина состояний экранов и переходы по жестам.
- `input/` — нормализация событий (`CLICK_EVENT` и `undefined`, long press из `sysEvent`, меню из `menuItemClickEvent`).
- `audio/` — захват PCM, индикатор уровня, отправка кадров.
- `main.ts` — `await waitForEvenAppBridge()`, восстановление из localStorage, старт, лог `[nod] ready`.

## Правила
- Ровно один контейнер с `isEventCapture: 1`. На CARD ввод ловит короткий `hint`, чтобы свайпы были событиями, а не прокруткой текста.
- Частые обновления (шаги агента, индикатор звука) — `textContainerUpgrade`, не rebuild. Смена экрана — rebuild **с `menuObject`**, иначе меню пропадёт.
- Двойной тап на IDLE (корень) — `shutDownPageContainer(1)`. На остальных — «назад/пропустить».
- Обрабатывай `CLICK_EVENT` и `undefined` одинаково.
- Long press может забрать ОС под меню — у каждой функции на long press есть путь через пункт меню.
- Микрофон: `audioControl(true, AudioInputSource.Glasses)` только после `createStartUpPageContainer`; после возвращения из фона включать заново.
- Сон WebView (Android): очередь, токен, текущий экран — в `setLocalStorage`; на foreground — перечитать очередь с сервера и переподключить WS.
- Значки — только из подтверждённого набора (итог фазы 0 в `docs/kb/decisions.md`).
- Тексты не длиннее бюджетов `glasses-ux.md`; бэкенд режет, плагин страхует.

## Частые ошибки
Вызов SDK до моста (тихо ничего), разные `containerID`/`containerName` в upgrade (тихо ничего), `zOrderIndex` не у всех контейнеров (страница не создаётся), больше 8 текстовых контейнеров, ввод до появления захватывающего контейнера (в симуляторе молча теряется).

Глифы (фаза 0, симулятор 0.9.5; на железе не проверено): кириллица рендерится; `✓ ✕ ʻ` пропадают — вместо них `●`, слова `Done`/`Skip`, `■`. Надёжный набор: `● ○ ▶ ━ ★ ▲ ▼ ◀ ■ □ ☆ ┃ — … « » №`. Подробно — `docs/kb/decisions.md` §Фаза 0; для замеров ширины текста — скилл `font-measurement` плагина `everything-evenhub`.
