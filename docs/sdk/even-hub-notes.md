# Even Hub SDK — выжимка для Nod

Своими словами по официальной документации https://hub.evenrealities.com/docs (прочитана 25.11.2026). Версии на эту дату: SDK `@evenrealities/even_hub_sdk` 0.0.14 (нужен Even App ≥ 2.2.9), симулятор 0.9.3, CLI 0.2.0. ⚠️ ПОПРАВКА (25.11.2026): установлены SDK 0.0.16 и симулятор 0.9.5; при расхождении прав `.d.ts` установленной версии. **Авторитетный источник сигнатур — `*.d.ts` в `node_modules/@evenrealities/even_hub_sdk`.** Перед кодом сверяйся с ними и со скиллами плагина `everything-evenhub`. Если документация и `.d.ts` расходятся — прав `.d.ts`, запиши расхождение в `docs/kb/open-questions.md`.

Разделы документации, которые стоит открыть при работе (агент `scout` может их скачать через WebFetch): `build/display`, `build/page-lifecycle`, `build/device-apis`, `build/contextual-menu`, `build/networking`, `build/background-lifecycle`, `test/simulator`, `ship/packaging`, `learn/claude-code`.

## Инструменты

| Что | Установка | Зачем |
|---|---|---|
| CLI `evenhub` (алиас `eh`) | `npm i -g @evenrealities/evenhub-cli` | `init` (app.json), `qr --url` (сайдлоад на очки), `pack` (.ehpk), загрузка билдов, тестеры |
| Симулятор | `npm i -g @evenrealities/evenhub-simulator` | `evenhub-simulator http://localhost:5173 [--automation-port 9898] [--glow]` |
| SDK | `npm i @evenrealities/even_hub_sdk@latest` в `glasses/` (не глобально) | мост к очкам |
| Шаблоны | `npx degit even-realities/evenhub-templates/<minimal\|text-heavy\|asr\|image> <dir>` | старт с готовым мостом; `asr` — с захватом звука |
| Плагин Claude Code | `/plugin marketplace add even-realities/everything-evenhub`, затем `/plugin install everything-evenhub` (в CLI: `claude plugin marketplace add …`, `claude plugin install …`) | 13 официальных скиллов: quickstart, template, glasses-ui, handle-input, device-features, test-with-simulator, simulator-automation, font-measurement, sdk-reference, cli-reference, design-guidelines, build-and-deploy, background-state |

## Как устроено

- Плагин — обычное веб-приложение в WebView внутри Even Realities App на телефоне (Android — Chromium, iOS — WKWebView). Очки только рисуют контейнеры и шлют события. Логика на очках не выполняется.
- **Первым делом `await waitForEvenAppBridge()`**. Вызовы SDK до готовности моста молча ничего не делают.
- Единственная подписка на события — `bridge.onEvenHubEvent(cb)`: внутри `textEvent`, `listEvent`, `sysEvent`, `audioEvent`, `menuItemClickEvent`.

## Экран

- 576×288 на глаз, 16 уровней зелёного, начало координат слева сверху. Нет HTML/CSS, нет фона и заливки — только рамки и содержимое.
- Контейнеры: текст, список, картинка. На странице максимум **4 картинки + 8 остальных**. **Ровно один** с `isEventCapture: 1` — он получает ввод.
- Общие поля: `xPosition`, `yPosition`, `width`, `height`, `containerID` (уникален), `containerName` (≤16 символов, уникален), `isEventCapture`, `zOrderIndex` (если задан хоть у одного — задать у всех, значения уникальны).
- Рамка (текст и список): `borderWidth` 0–5, `borderColor` 0–15, `borderRadius` 0–10 (так называется в SDK), `paddingLength` 0–32.
- **Текст**: слева сверху, без выравнивания, без размеров и жирности; `\n` — перенос; переполнение у контейнера с вводом прокручивается прошивкой. Лимиты: 1000 символов при создании и rebuild, 2000 в `textContainerUpgrade`. Полный экран ≈ 400–500 символов. `textColor` 0–4 — яркость (0 почти невидим), SDK 0.0.14+.
- **Список**: до 20 пунктов по 64 символа, подсветка прокрутки в прошивке, обновить можно только пересборкой страницы.
- **Картинка**: до 288×144, 4 бита серого; на создании пустая, заполняется `updateImageRawData` (не параллельно, ~800 мс на полный экран).
- Шрифт один, вшит в прошивку, не моноширинный. **Символы вне набора молча пропадают.** Надёжные значки из гайдлайнов: `━ ─ █▇▆▅▄▃▂▁`, `▲△▶▷▼▽◀◁`, `●○ ■□ ★☆`, `╭╮╯╰ │─`. Кириллица и ✓/✕ — **не подтверждены**, проверяем в фазе 0.
- Приёмы: «кнопка» — префикс `> `; выделение — переключать `borderWidth`; прогресс — `━`/`─`; страницы — нарезать текст ~400–500 символов.

## Жизненный цикл страницы

| Метод | Когда |
|---|---|
| `createStartUpPageContainer` | один раз при старте; возвращает код 0 = ок, 1 = параметры, 2 = размер, 3 = память |
| `rebuildPageContainer` | смена раскладки (вся страница, лёгкое мигание на железе; без `menuObject` меню пропадёт) |
| `textContainerUpgrade` | частые обновления текста без мигания; `containerID` и `containerName` должны совпасть, иначе тихо ничего |
| `shutDownPageContainer(1)` | выход с системным диалогом — **обязателен на корневой странице** (двойной тап); `0` — только внутренние страницы |

## Ввод

События `OsEventTypeList`: `CLICK_EVENT` (0; иногда приходит как `undefined` — обрабатывать оба), `SCROLL_TOP_EVENT` (1, свайп вверх), `SCROLL_BOTTOM_EVENT` (2, свайп вниз), `DOUBLE_CLICK_EVENT` (3), `LONG_PRESS_EVENT` (9) и `LONG_PRESS_RELEASE_EVENT` (10) — SDK 0.0.14+, приходят в `sysEvent` независимо от контейнера. Кольцо R1 даёт те же жесты с другим источником. Тап + долгое нажатие ОС забирает под своё контекстное меню — long press считать улучшением, а не единственным путём.

## Контекстное меню (SDK 0.0.14+)

`menuObject: { menuItems: [{ itemName, itemID }] }` в create/rebuild. До 10 пунктов, `itemName` ≤ 32 байта UTF-8 (читаемо ≤ 16 ASCII), `itemID` ≠ 0, уникален. Выбор приходит как `menuItemClickEvent.itemID`. Меню заменяется целиком при каждом rebuild. Открытие/закрытие меню даёт события foreground enter/exit (4/5) — это не уход из приложения, обработчики должны быть идемпотентны. Свой пункт выхода не добавлять.

## Микрофон

`bridge.audioControl(true, AudioInputSource.Glasses)` — старт (только после `createStartUpPageContainer`), `audioControl(false)` — стоп. Данные: `event.audioEvent.audioPcm` (Uint8Array), PCM 16 кГц, s16le, моно, 100 мс = 3200 байт на событие. Разрешение в `app.json`: `g2-microphone` (для телефона — `phone-microphone`).

## Картинки

- Контейнер: `ImageContainerProperty`, ширина 20–288, высота 20–144 (`index.d.ts:444-455`); на странице до 4 (`index.d.ts:799-812`); пустой при создании, данные кладёт `updateImageRawData` (`index.d.ts:1410`).
- Данные: `ImageRawDataUpdate.imageData` — `number[] | string(base64) | Uint8Array | ArrayBuffer`, лучше `number[]` (`index.d.ts:493-506`). Хост сам переводит картинку в 4-bit серый; не вышло — `imageToGray4Failed` (`index.d.ts:745-756`); размер вне диапазона — `imageSizeInvalid`.
- Яркость = уровень серого (16 уровней, 0 = выключен/чёрный, 15 = ярко-зелёный) — skill `everything-evenhub/glasses-ui` (раздел ImageContainerProperty). Линейная графика без дизеринга рендерится нормально; контейнер картинки не берёт `isEventCapture`.
- Наши иконки: PNG в градациях серого, чёрный фон (`tools/icons/make_icons.py`); bright = 255, dim ≈ 115 (45 %). Минимум контейнера 20×20 совпадает с иконкой заголовка.

## Прочее устройство

`getDeviceInfo` / `onDeviceStatusChanged` (батарея, надето ли), `getUserInfo`, `setLocalStorage` / `getLocalStorage`, IMU, геолокация, фото с телефона. Звука на очках нет, анимаций нет, выравнивания нет.

## Сеть

Два шлагбаума: (1) домен в `app.json` → `permissions[network].whitelist` (полный origin, без масок), (2) обычный CORS браузера. Whitelist **не обходит** CORS. Ключи в бандл не класть — `.ehpk` распаковывается. Для dev — `http://` по LAN, для продакшена — HTTPS.

## Фон и сон

iOS: WebView живёт. Android: может быть выгружен — память пропадает, WebSocket рвётся, захват звука останавливается. **Всё важное — в localStorage, при возвращении восстановить, переподключить WS, заново включить микрофон.**

## app.json (минимум для Nod)

```json
{
  "package_id": "com.ilianturtygin.nod",
  "edition": "202601",
  "name": "Nod",
  "version": "0.1.0",
  "min_sdk_version": "0.0.14",
  "entrypoint": "index.html",
  "permissions": [
    { "name": "network", "desc": "Connects to your Nod server to receive agent cards and send approvals.", "whitelist": ["http://localhost:8787"] },
    { "name": "g2-microphone", "desc": "Lets you give voice commands to your agent." }
  ],
  "supported_languages": ["en"]
}
```

`package_id`: сегменты с маленькой буквы, только буквы и цифры, без дефисов. `name` ≤ 20 символов. Упаковка: `npm run build && evenhub pack app.json dist -o nod.ehpk --sdk-ver 0.0.14`. ⚠️ ПОПРАВКА (26.11.2026): установлен SDK 0.0.16, поэтому `--sdk-ver 0.0.16`; готовый скрипт — `pnpm -C glasses run pack` (именно `run`: голый `pnpm pack` — встроенная команда pnpm), файл `glasses/helmi.ehpk`. Без сети CLI берёт встроенную таблицу (SDK 0.0.16 → min_app_version 2.2.10).

## Симулятор

- Не эмулятор железа: шрифт, уровни серого, тайминги BLE отличаются. Для раскладки и логики — да, для финальной визуальной приёмки — нет. У Nod очков нет, поэтому приёмка и съёмка демо — в симуляторе (`product/decisions.md` 25.11), а отличия от железа — риск, записанный в README.
- В окне: вверх, вниз, клик, двойной клик, удержание (long press). Скриншот кнопкой — RGBA PNG.
- Отладка: `RUST_LOG=debug evenhub-simulator …` (что дошло до симулятора), правый клик по webview → Inspect (консоль приложения).
- **Automation API** (`--automation-port 9898`, база `http://127.0.0.1:9898`): `GET /api/ping`, `GET /api/screenshot/glasses` (576×288 RGBA; «горит» = alpha > 0; яркость — в альфе), `GET /api/screenshot/webview`, `GET /api/console?since_id=N`, `DELETE /api/console`, `POST /api/input {"action": "up|down|click|double_click|long_press|long_press_release|context_menu"}`. Ввод до появления захватывающего контейнера молча теряется — ждать метку готовности в консоли (≥ 4 с). Выключение — убить процесс. Этим пользуется `verifier`.
