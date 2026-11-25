# Глоссарий Nod

Термин — определение — где подробно. Пути от `docs/`.

| Термин | Определение | Источник |
|---|---|---|
| Nod | Telegram-агент для очков Even G2: предлагает действия, пользователь подтверждает тапом | `product/dossier.md` |
| Карточка (Card) | Одно предложение агента: from, gist, proposal, preview, actions[], позиция в очереди | `product/api-contract.md` §Сущности; `product/spec.md` §4 |
| CardStatus | `thinking → pending → approved → executing → done / failed`; ещё `skipped`, `expired` | `product/api-contract.md` §Сущности |
| gist / proposal / preview | Суть входящего (≤90) / глагол действия (≤40) / что именно уйдёт (≤140) | `product/glasses-ux.md` §Бюджеты текста |
| Action | Исполняемое действие карточки: `tg.send_message`, `tg.send_link`, `cal.create_event`, `reminder.create` (stretch) | `product/api-contract.md` §Сущности |
| Составная карточка | Карточка с 2+ действиями, в очках `▶ 2 actions: …` | `product/glasses-ux.md` §CARD |
| approve / skip | Тап = подтвердить (исполнитель выполняет); двойной тап = пропустить / назад | `product/spec.md` §4 |
| Approve-before-send | Главный инвариант: ничего не уходит без approve | `product/spec.md` §0 |
| read_* | Инструменты чтения агента (`read_chat`, `find_chat`, `my_style`, `calendar_*`, `now`) — выполняются сразу | `product/agent.md` §Инструменты |
| propose_* | Инструменты предложения (`propose_reply`, `propose_send_link`, `propose_event`) — только черновик карточки | `product/agent.md` §Инструменты |
| finish | Служебный инструмент: завершает план, отдаёт gist и proposal | `product/agent.md` §Инструменты |
| Executor (исполнитель) | `backend/nod/executor.py` — единственное место записи во внешний мир, только для `approved` | `product/architecture.md` §Инварианты |
| Триаж | Быстрый вызов Haiku: нужно ли действие (`needs_action`, `reason`, `kind`) | `product/agent.md` §Два вызова |
| План | Вызов Sonnet с tool use, ≤ 6 итераций, готовит карточку | `product/agent.md` §Два вызова |
| my_style | Стиль ответа пользователя по его исходящим сообщениям | `product/agent.md` §Стиль пользователя |
| agent.step | WS-событие шага агента для экрана THINKING (≤32 символа) | `product/api-contract.md` §Сервер → клиент |
| Политика чатов | Личные — все кроме `NOD_CHAT_BLOCKLIST`; группы — из `NOD_GROUP_ALLOWLIST`; боты, каналы, служебные, архивные — никогда | `product/spec.md` §6 |
| ingest | Приём входящих Telethon `NewMessage` по политике чатов → `IncomingMessage` | `product/architecture.md` §Потоки данных |
| STT / SttProvider | Распознавание речи, провайдер из `.env` (Groq / OpenAI / Deepgram) | `product/architecture.md` §STT |
| S1 / S2 / S3 / S4 | Входящее → карточка (ядро) / голосовая команда / правка голосом / инициатива (stretch) | `product/spec.md` §2 |
| Demo path (демо-путь) | Пять шагов демо, которые не ломаем никогда | `product/spec.md` §7 |
| mock / live / replay | Плагин на моках без сети / всё по-настоящему / бэкенд проигрывает `tools/replay/*.jsonl` | `product/architecture.md` §Режимы |
| demoNow | Фиксированное «сейчас» в mock (`VITE_NOD_DEMO_NOW`) | `.env.example` |
| Pairing | Привязка очков к бэкенду кодом → токен в localStorage (не в mock/replay) | `product/architecture.md` §Привязка |
| Экраны очков | IDLE (корень), CARD, LISTENING, THINKING, DONE, OFFLINE, PAIRING | `product/glasses-ux.md` §Карта экранов |
| Even Hub | Платформа Even Realities: плагин = веб-приложение в WebView приложения на телефоне | `sdk/even-hub-notes.md` §Как устроено |
| Even G2 | Очки Even Realities, экран 576×288 монохром зелёный | `sdk/even-hub-notes.md` §Экран |
| R1 | Кольцо Even ($249): те же жесты, другой источник события | `sdk/even-hub-notes.md` §Ввод |
| `.ehpk` | Упакованный плагин (`evenhub pack`); распаковывается — ключей внутри быть не должно | `sdk/even-hub-notes.md` §app.json |
| app.json | Манифест плагина: package_id, name, permissions (network whitelist, g2-microphone) | `sdk/even-hub-notes.md` §app.json |
| waitForEvenAppBridge | `await` до любых вызовов SDK, иначе вызовы молча теряются | `sdk/even-hub-notes.md` §Как устроено |
| Контейнер | Текст / список / картинка с абсолютными координатами; ≤ 8 + 4 картинки на странице | `sdk/even-hub-notes.md` §Экран |
| isEventCapture | Флаг контейнера, получающего ввод; ровно один на странице | `sdk/even-hub-notes.md` §Экран |
| textContainerUpgrade | Обновление текста контейнера без мигания (≤2000 символов) | `sdk/even-hub-notes.md` §Жизненный цикл |
| rebuildPageContainer | Пересборка всей страницы (мигает); меню передавать заново | `sdk/even-hub-notes.md` §Жизненный цикл |
| shutDownPageContainer(1) | Выход с системным диалогом; обязателен по двойному тапу на корне | `sdk/even-hub-notes.md` §Жизненный цикл |
| Контекстное меню | `menuObject` в create/rebuild: до 10 пунктов; Nod: Command, Pause/Resume agent, Clear queue, Refresh | `sdk/even-hub-notes.md` §Контекстное меню; `product/glasses-ux.md` |
| foreground enter/exit | События 4/5 при открытии/закрытии меню — не выход из приложения | `sdk/even-hub-notes.md` §Контекстное меню |
| Automation API | HTTP-API симулятора (`--automation-port 9898`): консоль, скриншоты, ввод | `sdk/even-hub-notes.md` §Симулятор |
| everything-evenhub | Официальный плагин Claude Code со скиллами Even Hub | `sdk/even-hub-notes.md` §Инструменты |
| Telegram Dictator | Утёкший внутренний агент Telegram (не анонсирован) — контекст питча, не зависимость | `research/telegram-dictator.md` |
| Terminal Mode | Функция Even v2.2.0: голосовые команды кодинг-агентам с очков | `product/dossier.md` §2 |
| TVM Ventures | Спонсор из экосистемы TON; спецприз Best Telegram integration $1000 | `product/hackathon.md` §Призы |
| DoraHacks | Платформа сдачи хакатона (Submit Build делает Илиан) | `product/hackathon.md` §Что сдаём |
| Fable | Самая сильная модель, зовётся по совету оркестратора (скилл `nod-fable`) | `CLAUDE.md` §Fable |
