# Nod — контракт плагин ↔ бэкенд (v1)

Единственный источник формата. Изменение контракта = задача, меняющая общую систему → ревью Opus после неё. Типы TS живут в `glasses/src/api/types.ts`, модели Pydantic — в `backend/nod/schemas.py`; они обязаны совпадать (тест на совпадение по JSON-фикстурам `docs/product/fixtures/*.json`: `glasses/src/api/types.test.ts` и `backend/tests/test_fixtures.py`).

## Транспорт

- WebSocket `GET /ws?token=<pair_token>` — основной канал: сервер пушит события, клиент шлёт решения и аудио. Каждое сообщение — JSON `{type, payload}`; бинарные кадры — только PCM между `audio.start` и `audio.end`/`audio.cancel`.
- REST `/api/*` — то же самое для отладки и тестов (curl) и фолбэк, если WS упал.
- JSON, `snake_case`, время — ISO-8601 с часовым поясом.
- Авторизация (только `live`; `mock`/`replay` пропускают): все REST и WS требуют `Authorization: Bearer <token>` (или `?token=`), иначе 401 / закрытие WS. Исключения: `/api/health`, `/api/pair/*`, `/pair`. Токен выдаёт спаривание (ниже).
- CORS: разрешить origin симулятора и `*` в dev; preflight OPTIONS 204.

## Сущности

```ts
type CardStatus = 'thinking' | 'pending' | 'approved' | 'executing' | 'done' | 'failed' | 'skipped' | 'expired';

interface Card {
  id: string;                 // ulid
  version: number;            // int ≥1; сервер +1 при каждом изменении gist/proposal/preview/actions и при status thinking→pending после правки
  status: CardStatus;
  created_at: string;
  pending_at?: string;        // ставит сервер, когда статус стал pending; от него считается срок жизни
  source: 'incoming' | 'command' | 'proactive' | 'catch_up';  // proactive зарезервирован под S4 (stretch), в MVP не создаётся; catch_up — карточка после Resume, см. «Изменения»
  from: string;               // ≤24, «Amal», «Igor (group)»; заполнен всегда, и при thinking
  gist: string;               // ≤90; при thinking допустима ''
  proposal: string;           // ≤40, глагол: «Reply + add to calendar»; при thinking допустима ''
  preview: string;            // что именно уйдёт, целиком (≤4096 — лимит Telegram; v2 26.11: не обрезается ни бэкендом, ни очками — очки листают); при thinking допустима ''
  actions: Action[];          // для исполнителя; очки показывают только количество; при thinking допустим []
  queue_pos?: number;         // 1-based, заполняет сервер при отдаче очереди
  queue_total?: number;
  undo_ms?: number;           // только у approved: сколько мс осталось в окне отмены на момент отправки карточки; клиент считает обратный отсчёт по своим тикам
  parts?: number;            // сообщений в серии карточки (int ≥1, нет = 1); Split доступен при ≥ 2 и pending; в БД не хранится
  incoming?: string;          // v2 CP1.5: сырой текст входящей серии для S2 `msg` (сообщения через \n, голосовое — расшифровкой, фото — подписью); только память и WS, в БД и логи не пишется (INV-5); после перезапуска бэкенда нет → очки показывают gist
  has_voice?: true;           // v2 CP1.5: в серии было голосовое (S2 `who` · голосовое); как parts — в БД не хранится
  has_photo?: true;           // только если в серии карточки было фото и «Show photo to AI» сейчас сработает; в БД не хранится
}

type Action =
  | { kind: 'tg.send_message'; chat_id: string; chat_title: string; text: string; reply_to?: number }
  | { kind: 'tg.send_link'; chat_id: string; chat_title: string; url: string; text?: string }
  | { kind: 'cal.create_event'; title: string; start: string; end: string; attendees?: string[] }
  | { kind: 'reminder.create'; text: string; at: string };   // stretch

// v2 (26.11), CP1.5: только моки очков; в hello/REST и SQLite — с CP2 (F6, NF-4)
type ItemState = 'needs_you' | 'working' | 'waiting' | 'done' | 'failed';

interface Item {              // дело агента — единица экранов S6 (список) и S7 (дело), spec-v2 §1
  id: string;                 // ulid
  agent_id: string;           // 'inbox' | 'errands' | id кастомного агента
  title: string;              // ≤46, «Встреча с Alina в субботу»
  with?: string;              // ≤20, с кем дело: шапка S7 «Поручения · Alina»
  line: string;               // ≤46, одна фраза агента: «Alina ответила — нужно твоё ок»
  state: ItemState;
  was: string;                // S7 «было»: «Ты просил договориться на субботу.»
  now: string;                // S7 «сейчас»: что агент сделал/узнал, фразой
  ask?: string;               // S7 действие ▶ (вопрос юзеру), есть только при needs_you / failed / waiting
  act?: string;               // S7 короткая подпись пункта меню (глагол, ≤ 24 знаков: «Предложить 16:30»); Поручения ставят рядом с `ask`. Нет — очки пишут общий глагол, а `ask` идёт в тело вопросом
  card_id?: string;           // предложение-карточка, которую исполнит executor после тапа
  receipt_id?: string;        // чек «что ушло» (F4, CP2)
  updated_at: string;
}

interface RecentResult {    // итог карточки, пришедший, пока клиента не было
  card_id: string;
  ok: boolean;
  summary: string[];          // ok: строки экрана DONE; failed: []
  error: string;              // failed: ≤80 (v2 CP2); ok: ''
  version: number;            // v2 CP2: текущая version карточки (retry-решение несёт её)
  retry?: true;               // v2 CP2: failed и повторяемо — как card.failed.retry; после переподключения тап «повторить» работает
}

interface AgentStep { card_id: string; text: string }          // ≤32, «checking calendar»

interface Status {
  agent: 'live' | 'paused';
  mode: 'mock' | 'live' | 'replay';
  waiting: number;
  done_today: number;
  incoming: number; // серий в сборе или в работе (счётчик IDLE)
  incoming_from?: string; // отправитель, если открыта ровно одна серия; иначе нет
  hidden_today?: number; // F2-11: серий, которые триаж скрыл сегодня (местный день); по умолчанию 0, только число
  integrations: { telegram: 'ok' | 'down'; calendar: 'ok' | 'down'; stt: 'ok' | 'down'; ai: 'ok' | 'down' };
  lang: 'en' | 'ru'; // v2 CP5 (F21-1): язык интерфейса; очки при смене переключают словарь на лету
}
```

## Сервер → клиент (WS)

| type | payload | когда |
|---|---|---|
| `hello` | `{ status: Status, queue: Card[], recent: RecentResult[], now: string }` | всегда первое сообщение сервера после принятия WS, и после каждого переподключения; `queue` — все активные карточки (thinking, pending, approved, executing); `recent` — карточки, завершённые (done/failed) за последние `NOD_RECENT_RESULT_MINUTES` (10); `now` — часы сервера (в `replay` клиент ведёт свои часы от них). Клиент считает связь установленной, только когда пришёл `hello` |
| `status` | `Status` | изменился счётчик/режим/интеграция |
| `card.thinking` | `{ card_id, from }` | агент начал разбирать |
| `agent.step` | `AgentStep` | шаг агента (для экрана THINKING) |
| `card.new` | `Card` | карточка готова (`pending`) |
| `card.update` | `Card` | правка голосом, смена статуса |
| `card.done` | `{ card_id, summary: string[] }` | исполнено, строки для экрана DONE |
| `card.failed` | `{ card_id, error: string }` | короткая причина ≤80 |
| `error` | `{ code, message }` | ошибка; `code` ∈ `stale_card`, `unknown_card`, `unknown_item`, `bad_request`, `unauthorized`, `internal`; после `audio.end` без речи (тишина или расшифровка без букв) — `{code:'bad_request', message:'no_speech'}` |

## Клиент → сервер (WS)

| type | payload |
|---|---|
| `card.decide` | `{ card_id, decision: 'approve' \| 'skip' \| 'undo' \| 'split', version }`; `undo` — отмена в окне после approve (см. «Окно отмены»); `split` — разделить карточку серии (см. «Изменения», 26.11) |
| `card.look` | `{ card_id, version }` — «Show photo to AI» (явное действие пользователя, CP1 1.6): только по нему бэкенд качает фото серии и показывает его модели |
| `audio.start` | `{ purpose: 'command' \| 'edit', card_id?: string, sample_rate: 16000 }` |
| бинарный кадр | PCM s16le mono 16 кГц, как пришло из `event.audioEvent.audioPcm`; только между `audio.start` и `audio.end`/`audio.cancel` |
| `audio.end` | `{}` |
| `audio.cancel` | `{}` — сервер сбрасывает накопленное аудио, карточки не создаёт (для `edit` карточка возвращается из `thinking` в `pending` без смены текста, version+1) |
| `agent.set` | `{ state: 'live' \| 'paused' }` — `paused`: ИИ ничего не читает (решение 26.11); `live` после паузы может породить карточку `catch_up` |
| `queue.clear` | `{}` |
| `ping` | `{}` (каждые 15 с; сервер отвечает `pong`) |

## REST

| Метод | Путь | Что |
|---|---|---|
| GET | `/api/health` | `{ ok: true, mode }` |
| GET | `/api/status` | `Status` |
| GET | `/api/queue` | `Card[]` — все активные (thinking, pending, approved, executing; не done/failed/skipped/expired) |
| POST | `/api/cards/{id}/approve` | тело `{ version }` → 202, дальше `card.done`; версия не совпала → 409 с текущей `Card` |
| POST | `/api/cards/{id}/undo` | тело `{ version }` → 200, карточка снова `pending` (version+1); окно кончилось или версия не совпала → 409 с текущей `Card` |
| POST | `/api/cards/{id}/skip` | тело `{ version }` → 200; версия не совпала → 409 с текущей `Card` |
| POST | `/api/cards/{id}/split` | тело `{ version }` → 200 с исходной `Card` (уже `skipped`); версия не совпала или карточка не `pending` → 409 с текущей `Card`; нет такой → 404; `parts` < 2, память сервера пуста (перезапуск) или пауза → 409 `{code:'bad_request', message:'Split unavailable'}` |
| POST | `/api/cards/{id}/look` | тело `{ version }` → 202 (дальше `card.update` thinking, `card.update` pending); версия не совпала или карточка не `pending` → 409 с текущей `Card`; нет такой → 404; фото недоступно → 409 `{code:'bad_request', message:'Photo unavailable'}` |
| POST | `/api/command` | `{ text }` — команда текстом (для тестов без микрофона) |
| POST | `/api/dev/inject` | `{ chat, text \| voice_fixture }` — только `live`-dev и `replay`: сымитировать входящее |
| POST | `/api/pair/start` | → `{ pair_id, code }` (код 6 цифр, живёт 10 мин); на один адрес не больше `NOD_PAIR_MAX_LIVE_CODES` живых кодов (старейший вытесняется), всего не больше `NOD_PAIR_MAX_LIVE_CODES_TOTAL`, иначе 503 |
| GET | `/pair` | страница-форма для ноутбука (отдаёт бэкенд): ввод кода |
| POST | `/api/pair/confirm` | `{ code }` → 204; только с машины бэкенда (`NOD_PAIR_CONFIRM_HOSTS`, проверка Host и Origin), иначе 403 |
| GET | `/api/pair/{pair_id}` | `{ status: 'waiting' }` или `{ status: 'paired', token }` |

## Спаривание (только `live`)

Очки: `POST /api/pair/start` → показывают `code` и адрес `<backend>/pair`, опрашивают `GET /api/pair/{pair_id}`. Пользователь на ноутбуке открывает `/pair`, вводит код → `POST /api/pair/confirm`. Опрос возвращает `paired` + `token` один раз (32 случайных байта, urlsafe, без срока; отзыв — удалить строку в БД). `mock` и `replay` спаривание пропускают.

## Вход из плагина Even без кода сопряжения (29.11)

| Метод | Путь | Ответ |
|---|---|---|
| POST | `/api/plugin/signin` | публичный (через туннель), без тела → `201 {"token": "..."}`: токен очков ожидающего пользователя со своей связью Telegram. `429 {"code": "rate_limited"}`: больше `NOD_PLUGIN_SIGNIN_PER_MINUTE` (10) вызовов в минуту на всех. `429 {"code": "full"}`: достигнут `NOD_PLUGIN_SIGNINS_PER_DAY` (свой, по умолчанию = `NOD_NEW_USERS_PER_DAY`; бота не уменьшает). Брошенный вход старше `NOD_PLUGIN_PENDING_TTL_MIN` (60) стирается |
| POST | `/m/api/telegram/phone` `{phone}` | `204` код отправлен; `400 {"message": bad_phone\|flood\|failed}` |
| POST | `/m/api/telegram/code` `{phone, code}` | `204` вошёл (или дальше облачный пароль: `GET /m/api/telegram/state` → `password`); `400 {"message": wrong_code\|expired\|flood\|failed}` |
| POST | `/m/api/telegram/password` `{password}` | `204` / `400` (уже был) |
| GET | `/m/api/telegram/state` | `{"state": login\|password\|connected\|error}` |

Плагин открывает `/m/telegram` (страницу входа; форма «Войти по номеру телефона») с `Authorization: Bearer <token>`. Все `/m/api/telegram/*` работают на связи пользователя этого токена, не владельца; `/api/telegram/*` по-прежнему только локально. Номер, код и пароль не пишутся в лог и не хранятся.

Аккаунт Telegram уже принадлежит пользователю (владелец): после входа тот же токен переходит к нему, ожидающий дубль стирается со всеми строками, временная сессия закрывается на стороне Telegram (`log_out`) и её файл удаляется. Если аккаунт принадлежит ещё не вошедшему пользователю бота, вход отклоняется (`state: error`).

## Идемпотентность и гонки

- `approve` дважды → второй раз 200 без повторного выполнения (статус уже не `pending`).
- Карточка в `pending` дольше `NOD_CARD_TTL_MINUTES` (по умолчанию 120) с момента `pending_at` → сервер ставит `expired` и шлёт `card.update`; исполнять нельзя.
- Версия: `card.decide` / REST approve|skip с `version` ≠ текущей → сервер ничего не делает, шлёт `error {code:'stale_card'}` и `card.update` с текущей карточкой (REST: 409 с текущей карточкой). Повторный approve с той же версией — 200 без повторного выполнения (approve версию не меняет).
- `audio.start` с `purpose: 'edit'` → сервер ставит карточку в `thinking` (version+1, `card.update`), после правки — `pending` (version+1).
- `card.look` (или REST look): сервер ставит карточку в `thinking` (version+1, `card.update`), качает фото в память, агент перерисовывает черновик с картинкой, карточка снова `pending` (version+1, `card.update`). Сбой (фото удалено или больше `NOD_PHOTO_MAX_BYTES`, ошибка агента): карточка возвращается в `pending` с прежним текстом (version+1) и приходит `error {code:'internal', message}`; `message` = `Photo unavailable`, если не вышло достать фото. Нет фото в памяти сервера (перезапуск) или у карточки нет `has_photo` → `error {code:'bad_request', message:'Photo unavailable'}`, карточка не меняется. Устаревшая `version` → `stale_card`, как у `card.decide`.
- Окно отмены: approve ставит карточку в `approved` и держит её `NOD_UNDO_SECONDS` (5; в `replay` умножается на `NOD_REPLAY_TIME_SCALE`) на сервере; исполнитель стартует только после окна и только если карточка всё ещё `approved` (атомарный захват `approved→executing`, он же защита от двойной отправки). `undo` с текущей `version` внутри окна → `pending`, version+1, срок жизни (`pending_at`) идёт заново, в исполнитель ничего не уходит. `undo` после окна ничего не меняет: WS получает `card.update` с текущей карточкой, REST — 409; отправка идёт как обычно. approve со старой версией после undo — `stale_card`.
- Если клиент отключился посреди `executing` — исполнение продолжается, результат придёт в `hello.recent` после переподключения: клиент показывает DONE/FAILED для своих карточек, которые до обрыва были `approved`/`executing`.
- Бэкенд перезапустился: `executing` становится `failed` (error «Unknown result») без повтора — отправка не идемпотентна; `approved` (ещё в окне отмены, ничего не ушло) возвращается в `pending` (version+1); `thinking` правки возвращается в `pending`, `thinking` без содержимого — `failed`.
- Исполнитель проверяет политику всех чатов карточки до первой отправки; если часть действий уже выполнена и следующее упало, `error` начинается с «Sent part;».
- Токен спаривания отдаётся `GET /api/pair/{pair_id}` один раз; после выдачи, истечения кода или исчерпания попыток — 404.

## v2 CP2 (26.11, оркестратор) — дополнения

Совместимо с v1: новые поля необязательные, старые клиенты их игнорируют.

```ts
interface Card {              // + к v1
  agent_id?: string;          // чей это черновик: 'inbox' (нет поля = inbox) | 'errands' | id кастомного; очки ведут карточку в экран этого агента
}

interface AgentTile {         // плитка главного S1 (F5)
  id: string;                 // 'inbox' | 'errands' | …
  name: string;               // ≤20, «Входящие» / «Inbox» — бэкенд отдаёт на языке User.lang
  icon_key: 'inbox' | 'errands' | 'clients' | 'pitcher' | 'digest' | 'post' | 'calendar' | 'star' | 'generic';
  line: string;               // ≤46, одна фраза статуса: «Amal ждёт ответа» / «Всё спокойно»
  needs_you: number;          // дел/карточек, где нужен тап; > 0 → яркая иконка и рамка
  paused?: true;
}

interface Receipt {           // чек «что ушло» (F4, S8) — собственный исходящий текст юзера, не сырой текст собеседника (INV-5 не задет)
  id: string;
  card_id: string;
  kind: 'tg.message' | 'cal.event';
  target: string;             // ≤24, кому / какой календарь
  at: string;                 // ISO, когда реально ушло
  text: string;               // что ушло, целиком (≤4096 UTF-16)
  ref: string;                // tg message id / google event id
  read?: boolean;             // tg: прочитано собеседником (если известно)
}
```

| Сервер → клиент | payload | когда |
|---|---|---|
| `hello` | + `agents: AgentTile[]`, `items: Item[]` (все незакрытые + `done` за сегодня) | как в v1 |
| `agents` | `{ agents: AgentTile[] }` | изменилась любая плитка (текст; иконки не пересылаются — F5-5) |
| `item.upsert` | `Item` | дело создано или изменилось |
| `card.done` | + `receipt_id?: string` | исполнено, есть чек |
| `card.failed` | + `retry?: true` | ошибку можно повторить («Не получилось отправить Amal. Повторить?») |

| Клиент → сервер | payload |
|---|---|
| `card.decide` | `decision` += `'retry'` — только для `failed` с `retry`; создаёт новое исполнение с тем же текстом через окно отмены |
| `client.state` | `{ foreground: boolean }` — Helmi открыт на очках; пока `true`, бот не шлёт уведомления (F3-3) |
| `audio.start` | `purpose` += `'agent'` — удержание внутри агента: `{ purpose: 'agent', agent_id, item_id?: string }` → «сказать иначе» для дела или правка агента (F18, F7-4) |
| `item.act` | `{ item_id }` — тап по ▶ на S7 у дела без `card_id` (например, `waiting` + «Напомнить им сейчас?»): бэкенд запускает агента, тот готовит карточку; ответ — `item.upsert` (`needs_you` + `card_id`). Ручной тап не считается в лимит пинков F17-1 |
| `item.dismiss` | `{ item_id }` — тап «Понял» на S7 у заметки: дело `needs_you` без `card_id` и без `ask` (например, агент позвал пользователя через `call_user`). Дело становится `done`, ответ — `item.upsert` и `agents` (счётчик плитки уменьшается); бот не пишет повторно, ничего не отправляется. Дело поручений (`agent_id='errands'`) не закрывается: `bad_request`, оно живёт дальше. Иначе `bad_request`, неизвестное дело — `unknown_item` |

| REST | |
|---|---|
| `GET /api/receipts/{id}` | `Receipt` (Bearer); нет такого — 404 `{code: 'unknown_receipt'}` |
| `GET /google/start` → 302 Google, `GET /google/callback` | OAuth (F8), только с машины бэкенда или через туннель; scopes ровно `calendar.events`, `calendar.readonly`, `drive.file` |

Хранение (NF-4): `items`, `agents`, `receipts` — в SQLite (служебные таблицы бэкенда `errands`, `nudges` — не на проводе); в `items` и `receipts` нет сырого текста собеседников (INV-5), только фразы агента и собственный исходящий текст.

## v2 CP4 (26.11) — агенты словами

Совместимо с CP2: новые поля необязательные. Ответы бэкенда, которые видит пользователь (тост, строки «Понял так»), приходят на `NOD_LANG`.

```ts
type DisplayMode = 'cards' | 'compact' | 'prompter';   // F14; по умолчанию 'cards'
type Section = 'about' | 'style' | 'people' | 'projects' | 'agents';   // разделы базы знаний (F13)
type ActionKind = 'reply' | 'fact';                      // подмножество propose_*: propose_reply, propose_fact

interface AgentTile {                                    // + к CP2
  display_mode: DisplayMode;                             // очки рисуют экран агента по нему; всегда присутствует
}

interface Scope {                                        // где работает агент
  kind: 'all_private' | 'chats' | 'topic';               // все личные | список | по теме
  chat_ids: string[];                                    // kind='chats': id чатов (с телефона)
  chat_names: string[];                                  // kind='chats': ключи совпадения — названия, которые бэкенд не смог привязать к id; сопоставляются только с названием ГРУППЫ (без учёта регистра), личный чат по названию не совпадает никогда
  chat_labels: string[];                                 // только для показа: «Название (@username)» привязанных чатов; никогда не сопоставляется и не читается при повторной привязке (в запросах необязательно, по умолчанию [])
  topic: string;                                         // ≤ 60; kind='topic': о чём сообщения («цены и сроки для клиентов»)
}

interface AgentSpec {                                    // анкета агента (F11-1)
  name: string;                                          // ≤ 20 UTF-16
  icon_key: IconKey;                                     // новому агенту — clients/pitcher/digest/post/calendar/star/generic; у базовых inbox/errands
  scope: Scope;
  triggers: Array<'message' | 'command' | 'schedule'>;   // 'schedule' хранится, пока не запускается
  instruction: string;                                   // ≤ 2000; системный промпт агента (у базовых пусто, пока пользователь не сказал своё)
  rules: string[];                                       // ≤ 10 по ≤ 120
  allowed_actions: ActionKind[];                         // что агент может предложить; отправляет всё равно только исполнитель по тапу
  when_to_call: string;                                  // ≤ 120: когда звать пользователя
  display_mode: DisplayMode;
  access: Section[];                                     // какие разделы базы знаний агент читает (по умолчанию [])
}

interface Understood { where: string; does: string; calls: string }   // три строки S11: where и does ≤ 46, calls ≤ 92 (две строки на очках); UTF-16, длиннее — сервер сокращает по слову с «…»

interface DraftQuestion {                                // ≤ 2 на анкету (F11-4); «пропустить» — клиентский вариант по умолчанию
  text: string;                                          // ≤ 60
  options: Array<{ label: string;                        // ≤ 20, 2–3 варианта
                   scope?: Scope; display_mode?: DisplayMode; when_to_call?: string }>;   // что меняет вариант в анкете
}

interface AgentDraft {
  spec: AgentSpec;
  understood: Understood;
  assumed: Array<'scope' | 'triggers' | 'instruction' | 'allowed_actions' | 'when_to_call' | 'icon_key' | 'display_mode'>;   // додуманное: пометка «(предположил)»
  questions: DraftQuestion[];                            // 0–2; лишние бэкенд отрезает
}

interface HistoryEntry {                                 // «История изменений» (F12-2)
  id: string;
  at: string;                                            // ISO
  source: 'glasses' | 'phone';
  summary: string;                                       // ≤ 46: «Писать сухо, без извинений»
  before: { instruction: string; rules: string[] };
  after:  { instruction: string; rules: string[] };
}

interface AgentDetail {                                  // P3
  id: string; name: string; icon_key: string;
  kind: 'base' | 'custom';
  created_via: 'seed' | 'voice' | 'phone' | 'template';
  created_at: string;
  enabled: boolean; paused: boolean;
  spec: AgentSpec;                                       // у базовых scope/triggers/allowed_actions — по умолчанию их роли
  history: HistoryEntry[];                               // новые первыми
}
```

### Голос: контекст экрана

`audio.start` (WS) и `POST /api/command` получают необязательное поле `context`, только при `purpose: 'command'`:

| `context` | что делает речь |
|---|---|
| нет | как раньше: поручение или команда |
| `'home'` | главный экран, удержание. Бэкенд разбирает фразу по смыслу (`route_voice`, класс `agent`): «сделай агента, который…» → `agent.draft` (S11); «договорись с Alina на субботу» → поручение (как без `context`); остальное → обычная команда (карточка команды). Не смог разобрать — черновик агента (решение 26.11) |
| `<agent_id>` | внутри агента → **править агента**: STT → переписать `instruction`/`rules` → `agent.edited` (S12); текущий `pending` черновик этого агента пересобирается (тот же `card_id`, `card.update` thinking → pending) |

Нет ИИ-ключа или пауза (`agent.set paused`) → `error {code:'bad_request', message:'paused' | 'ai_off'}`, без STT и модели. `purpose: 'agent'` (удержание на деле поручения) не меняется. Неизвестный `agent_id` → `error {code:'unknown_agent'}`.

### WS

| Сервер → клиент | payload | когда |
|---|---|---|
| `agent.draft` | `{ draft_id: string, trial?: { count }, trial_error?: 'telegram_off' \| 'empty' \| 'model', origin?: 'import' } & AgentDraft` | после `context:'home'`; ровно одно из `trial` / `trial_error` (F30-4): нет пробного прогона (Telegram выключен / сбой модели / `empty`: за последние 48 ч нет ни одного входящего сообщения в разрешённых чатах — считаются только сообщения не старше 48 ч) — `trial_error`, такой черновик можно показать, но нельзя нанять; черновик живёт в памяти сервера (8 последних). Повторная диктовка на главном — новый `draft_id`. `origin:'import'` (F24): черновик пришёл из импорта рецепта по ссылке, а не с голоса — `questions: []`, `persona` из рецепта (занятый герой заменён); «Нанять» → `agent.create` как обычно, с той же проверкой прогона. Поля `origin` нет — черновик с голоса |
| `agent.created` | `{ agent_id }` | после `agent.create`; сразу вслед — `agents` с новой плиткой |
| `agent.edited` | `{ agent_id, history_id, toast: string }` | правка применена и записана; приходит сразу, не дожидаясь пересборки карточки; `toast` ≤ 46 («Писать сухо, без извинений») — вторая строка S12, первая — клиентская «Запомнил для «{name}»». Карточка агента пересобирается в фоне: `card.update` thinking → pending с тем же `id` (INV-8). Поля `card_id` нет |
| `agents` | `{ agents: AgentTile[] }` | после создания, удаления, паузы, правки вида |
| `error` | `code` += `unknown_agent`, `unknown_draft`, `trial_required` | |

| Клиент → сервер | payload |
|---|---|
| `agent.create` | `{ draft_id, answers?: Array<{ question: number, option: number \| null }> }` — тап на S11. `option: null` = «пропустить» (остаётся значение по умолчанию). Ответ: `agent.created` + `agents`. Агент создаётся включённым, `kind='custom'`, `created_via='voice'` |
| `agent.rollback` | `{ agent_id, history_id }` — тап на тосте ≤ 5 с (SHOULD); ответ: `agent.edited` с `toast` = «Вернул прежнее» и `history_id` новой записи |

### REST для телефона (`/m/api`, cookie сессии телефона, Origin = Host как у остальных записей)

| Метод | Путь | Тело → ответ |
|---|---|---|
| GET | `/m/api/agents` | `AgentTile[]` (все, включая выключенные и на паузе) |
| GET | `/m/api/agents/{id}` | `AgentDetail` + `recent_items: {title, state, updated_at}[]` (≤ 10 последних дел агента, новые первыми, без текстов переписки; для P3 «История дел»); нет такого — 404 `no_such_agent`. Остальные ответы с `AgentDetail` поля не несут |
| POST | `/m/api/agents/draft` | `{ text }` → `AgentDraft` (чат P2). Нет ключа ИИ — 503 `ai_off`; сбой модели — 502 `ai_error` |
| POST | `/m/api/recipes/{code}/import` | `{ scope? }` → 201 `{ draft_id, spec, persona, trial?: { count, scanned, examples }, trial_error?: 'telegram_off' \| 'empty' \| 'model', glasses: boolean }` (F24-2, F30-4). Агента не создаёт: делает черновик из рецепта (без вопросов), гонит пробный прогон и шлёт на очки `agent.draft` с `origin:'import'`; имя занято — «имя 2». `glasses` — очки открыты: телефон пишет «Открыл на очках — подтверди» и цифру прогона (или причину). Очки не открыты и прогон есть — кнопка «Создать» = `POST /m/api/agents/factory/create { spec, persona }` (та же проверка `trialed`). Нет рецепта — 404 |
| POST | `/m/api/agents` | `{ spec: AgentSpec }` → 201 `AgentDetail` (`created_via='phone'`); имя занято — 409 (`name is taken`); спеку не пробовали (`POST /m/api/agents/factory/trial`; он отвечает 409 `empty`, если за 48 ч нет сообщений — прогона нет, нанять нельзя) — 409 `trial_required` (F30-4); не проходит схему — 422. Названия чатов бэкенд привязывает к `chat_ids` сам (см. «Честность черновика») |
| PATCH | `/m/api/agents/{id}` | любое из `{ instruction, rules, display_mode, access, paused, scope, triggers, when_to_call }` → `AgentDetail`. Смена `instruction`/`rules` пишет `HistoryEntry` (`source:'phone'`, `summary` собирает бэкенд из изменённых полей). `access` реально меняет, что агент может прочитать (`read_memory`). Базовым нельзя менять `scope`/`triggers`; `about` базовому `inbox` по-прежнему недоступен всегда (приватность) |
| POST | `/m/api/agents/{id}/rollback/{history_id}` | → `AgentDetail`: вернулось состояние `before`, добавлена новая запись истории; нет записи — 404 `no_such_history` |
| DELETE | `/m/api/agents/{id}` | 204; только `custom`, базовому — 409 `base_agent`; открытые карточки агента получают `skipped` |

Каждое изменение (создание, удаление, пауза, вид, правка) бэкенд рассылает очкам событием `agents`.

### Честность черновика и привязка чатов

- `Understood.where` и `calls` бэкенд строит сам из `spec` (`where` — из `scope`, `calls` — «Зову тебя: {when_to_call}» или «Тебя не зову»); от модели только `does` (первое лицо, ≤ 46, сокращается по границе слова). Любое поле анкеты с лимитом длины (имя, подписи вариантов, текст вопроса, `topic`, `when_to_call`, `rules`) бэкенд подгоняет под лимит (UTF-16), а не отклоняет черновик.
- Привязка `chat_names` → `chat_ids` при черновике и при создании: ГРУППА — по точному уникальному названию; ЛИЧНЫЙ чат — только по точному `@username` (отображаемое имя выбирает кто угодно). Привязанный чат совпадает только по id; его название уходит из `chat_names` и показывается в `chat_labels`. Не нашлось — остаётся в `chat_names`, строка `where` = «Не нашёл чат: …», в `assumed` добавляется `scope`; выбрать чаты точно можно на телефоне (P3).
- Ошибки `agent.create`: нет такого черновика — `unknown_draft`; у черновика нет пробного прогона (`trial_error`) — `trial_required` (агент не создаётся, черновик остаётся); имя занято или пустая инструкция — `bad_request` (`message` = `name is taken` / `instruction is empty`), черновик остаётся и тап можно повторить.
- Плитка кастомного агента с делом `needs_you`: `line` — короткая фраза («Ждёт тебя: 1» / «1 needs you»), а не текст заметки агента; заметка видна в списке дел.
- `item.dismiss` не закрывает дело поручений (`agent_id='errands'`): `bad_request`, поручение живёт дальше.

### Как агент попадает в работу (F11-5)

Новое сообщение в чате: политика чатов и пауза (глобальная и агента) → триаж (Haiku) получает краткие описания включённых агентов, чей `scope` подходит чату, и выбирает одного (по умолчанию `inbox`) → карточка и дела появляются под плиткой этого агента (`Card.agent_id`). Системный промпт кастомного агента — его `instruction` + `rules` поверх тех же инструментов `read_*`/`propose_*`, что у `inbox`; инструментов записи нет.

## v2 CP4: файлы и MCP

База знаний общая для всех ИИ пользователя (решение 26.11): файлы лежат в `Helmi Memory / Файлы` на Диске. Лимит одной загрузки — `NOD_UPLOAD_MAX_MB` (25). Отправка людям от этого не меняется: только executor по тапу (INV-1).

### REST для телефона (`/m/api`, cookie сессии)

| Метод | Путь | Тело → ответ |
|---|---|---|
| GET | `/m/api/files` | `[{ id, name, link }]` — файлы раздела «Файлы». Диск не подключён — 409, сбой Диска — 502; тело ошибки — фраза на `NOD_LANG` |
| POST | `/m/api/files` | `multipart/form-data`, поля `files` (один или несколько) → `[{ id, name, link }]` загруженных. Больше лимита — 413; нет файлов — 400; Диск не подключён — 409; сбой Диска — 502 |
| GET | `/m/api/mcp-keys` | `[{ id, label, created_at, last_used_at }]` действующих ключей; самого ключа нет никогда |
| POST | `/m/api/mcp-keys` | `{ label }` → `{ id, key }`: ключ `hlm_…` виден только в этом ответе (хранится хэш) |
| DELETE | `/m/api/mcp-keys/{id}` | 204; ключ отозван; нет такого или уже отозван — 404 |

### MCP-сервер (`POST /mcp`, JSON-RPC 2.0 по HTTP)

Заголовок `Authorization: Bearer hlm_…` (личный ключ из P6). Без ключа, с неизвестным или отозванным — 401 `WWW-Authenticate: Bearer`. Не больше 30 вызовов в минуту на ключ — иначе 429 `Retry-After: 60`. Тело больше лимита загрузки (+ base64 и обёртка) — 413. `GET /mcp` — 405 (потока от сервера нет).

| Метод | Что делает |
|---|---|
| `initialize` | `{ protocolVersion, capabilities: { tools: {} }, serverInfo: { name: 'helmi' } }`; версии 2025-06-18, 2025-03-26, 2024-11-05 |
| `notifications/*` (без `id`) | 202, без ответа |
| `ping` | `{}` |
| `tools/list` | `add_file`, `list_files` |
| `tools/call` `add_file` | `{ name, content_base64, mime? }` → текст `«{id}: {link}»`; слишком большой или битый base64 — `isError: true` с фразой |
| `tools/call` `list_files` | строки `«{name}: {link}»` или «файлов нет» |

Других инструментов нет: ключ не читает чаты, не отправляет и не видит память. Неизвестный инструмент — ошибка JSON-RPC `-32602`.

## v2 CP5: язык интерфейса (F21-1)

Язык хранится в SQLite (`prefs`, ключ `lang`); `NOD_LANG` — только начальное значение (сохранённый язык после перезапуска сильнее). Меняется только интерфейс: фразы бэкенда, страницы телефона, словарь очков. Черновики и ответы остаются на языке переписки. Уже созданные папки Диска не переименовываются.

- `PUT /m/api/lang` `{ lang: 'ru' | 'en' }` → 204 (сессия телефона, Origin = Host; другой язык — 422).
- Очкам язык приходит в `Status.lang`: в `hello.status` при подключении и событием `status` при смене (отдельного события нет). Очки меняют словарь и перерисовывают текущий экран.
- Названия базовых агентов («Входящие»/«Inbox») переписываются в таблице `agents`, плитки уходят событием `agents`.

## Изменения v1

Закрыты вопросы `docs/kb/open-questions.md` №8–12, 15, 17–19 (решение оркестратора, 25.11).

| № | Что |
|---|---|
| 8 | Все WS-сообщения — `{type, payload}`; бинарные кадры только PCM между `audio.start` и `audio.end`/`audio.cancel` |
| 9 | `thinking`: `gist`/`proposal`/`preview` могут быть `''`, `actions` — `[]`, `from` заполнен; бюджеты — максимумы, минимум 0 |
| 10 | `source: 'proactive'` остаётся в enum, зарезервирован под S4, в MVP не создаётся |
| 11 | Срок жизни `pending` = `NOD_CARD_TTL_MINUTES` (120) от `pending_at`; новое поле `Card.pending_at?` |
| 12, 19 | `hello.queue` и `GET /api/queue` — все активные карточки; `hello` всегда первое; связь «up» только по `hello` |
| 17 | Новое клиентское сообщение `audio.cancel {}` |
| 18 | `Card.version`; `card.decide` и REST approve/skip несут `version`; несовпадение → `stale_card` / 409; `audio.start edit` → `thinking` |
| 15 | Спаривание: `/api/pair/start`, `/pair`, `/api/pair/confirm`, `/api/pair/{id}`; Bearer-токен на WS и REST; старый `POST /api/pair {code}` удалён |
| — | Коды `error`: `stale_card`, `unknown_card`, `bad_request`, `unauthorized`, `internal` |
| — | CP1 1.9, окно отмены (25.11): `card.decide.decision` += `'undo'`; REST `POST /api/cards/{id}/undo`; `Card.undo_ms?` (оставшееся окно у `approved`); перезапуск в окне: `approved` → `pending`, а не `failed` |
| — | Ревью фазы 2: `hello.recent` и `hello.now`; токен спаривания выдаётся один раз; восстановление после перезапуска; `/pair` и `/api/pair/confirm` только с машины бэкенда (`NOD_PAIR_CONFIRM_HOSTS`, Host, Origin) |
| — | CP1 1.4, счётчик серии (25.11): `Status.incoming: number` и `Status.incoming_from?: string`. Серия открыта (собирается) → `incoming` ≥ 1; ровно одна открытая серия → `incoming_from` = имя отправителя (≤ 24), иначе поля нет. Серия в триаже/агенте считается в `incoming` без имени. Меняется — сервер шлёт `status`. Карточка новой серии для чата с `pending`-карточкой приходит как `card.update` (version+1), а не `card.new` ⚠️ УСТАРЕЛО (26.11): теперь всегда `card.new`, см. «склейка и Split» |
| — | CP1 1.6, фото по запросу (25.11): `Card.has_photo?: true`; клиент → сервер `card.look {card_id, version}` и REST `POST /api/cards/{id}/look {version}`; новых кодов `error` нет. Без этого действия фото не качается и в ИИ не уходит |
| — | CP1 1.12, пауза (26.11): `Card.source` += `'catch_up'`. Пауза = бэкенд не читает и не шлёт в ИИ ничего, помнит только число пропущенных сообщений по чатам. `agent.set live` с N > 0 пропущенных → одна карточка `catch_up` (`from` «Nod», `actions: []`; уже висящая обновляется как `card.update`). `approve` = разобрать: бэкенд читает последние сообщения этих чатов (≤ N на чат, политика чатов) и ведёт их как обычные серии; `skip` = ничего не читается. Это не запись во внешний мир: окна отмены и исполнителя нет, после любого решения карточка сразу `skipped` (`card.update`), клиент не показывает SENDING. Фикстура `card-catch-up.json`. «Show photo to AI» в паузе → 409 `bad_request` |
| — | CP1 1.12, серия и висящая карточка: обновляя `pending`-карточку чата, агент и триаж получают прежние элементы серии плюс новые (≤ 20). Если по всей серии ничего не предлагается, старая карточка тихо снимается: `skipped` + `card.update`, без `card.failed` ⚠️ УСТАРЕЛО (26.11): старая карточка не трогается |
| — | CP1 1.12, склейка и Split (26.11): склейка серии только до показа карточки. Карточка уже создана (`card.new`) → любое следующее сообщение чата открывает новую серию и даёт новую `card.new`; старая карточка не меняется (`card.update` по серии больше не приходит). `Card.parts?: number` (сообщений в серии, нет = 1; в БД не хранится); `card.decide.decision` += `'split'`, REST `POST /api/cards/{id}/split {version}`. Split при `parts ≥ 2` и `pending`: исходная карточка → `skipped` (`card.update`), каждое сообщение серии идёт отдельной серией через триаж и агента (триаж «нет» — тихо, поэтому карточек может быть меньше N). Ничего не отправляется. Элементы серии бэкенд держит только в памяти: после перезапуска `error {code:'bad_request', message:'Split unavailable'}`, карточка остаётся. Устаревшая `version` → `stale_card` |
| — | v2 CP1.5 (26.11): `Card.preview` без бюджета 140 — целиком, до 4096 (лимит Telegram); обрезка запрещена (`spec-v2.md` §0.3), очки листают. Новый тип `Item` (S6/S7) — пока только моки очков, на проводе с CP2 |
| — | v2 CP1.5 (26.11): `Card.incoming?` — текст входящей серии для S2 (≤ 6 строк целиком, длиннее — «… ещё N строк» и свайп). Не хранится (INV-5), после перезапуска бэкенда отсутствует |
| — | v2 CP1.5 (26.11): `Card.has_voice?` (не хранится), `Item.with?` (шапка S7) |
| — | v2 CP2 (26.11): `audio.start {purpose:'agent'}` без `item_id` → `bad_request` (правка самого агента — CP4). Карточка дела пропущена/устарела → дело `waiting`, `card_id` снят. `item.act` для дела без карточки |
| — | v2 CP2: error ≤ 80 (`card.failed.error`, `Card.error`/`RecentResult.error`; было 40). Таймаут отправки: «Не знаю, ушло ли {имя ≤24}. Проверь в Telegram.» без `retry` |
| — | v2 CP2: код `error` `unknown_item` (`item.act` с неизвестным `item_id`); `item.act` на паузе, для дела с карточкой или без дела-поручения → `bad_request` |

## v3 B1 (27.11, ведущий) — контракт этапа B
Источник: `tz-v3.md` §1–2, `i18n.md`, `spec-v3-additions.md`. Агенты B2 пишут против этого раздела; не хватает поля — пишут ведущему, сами не добавляют. Код моделей — `backend/nod/schemas.py` (зеркало `glasses/src/api/types.ts`), схема — `backend/nod/db.py`.

### F25 — пользователь и изоляция (INV-10)
- Таблица `users(id TEXT PK, tg_user_id INTEGER UNIQUE, bot_chat_id INTEGER, ui_lang TEXT, reader_langs TEXT /*JSON*/, plan TEXT DEFAULT 'pro', privacy_mode TEXT DEFAULT 'all_except', quiet_until TEXT, paused INTEGER DEFAULT 0, spend_limit_tokens_day INTEGER, created_at TEXT)`.
- **Миграция:** существующие данные → `users.id = 'u1'` (Илиан): нынешняя сессия Telethon, токен Google, бот-чат, агенты, дела, память, MCP-ключи, сопряжённые очки. Повторный вход не нужен. Все тесты и e2e `cp-5` зелёные на одном юзере до появления второго.
- Во всех таблицах `user_id TEXT NOT NULL` + индекс; уникальные ключи становятся составными (`(user_id, …)`). `prefs` → `(user_id, key)`.
- Доступ к данным — только через объект с привязанным `user_id` (рекомендация: `UserHub` на юзера: свой Telethon-клиент, очередь, executor, агенты; общий — только процесс и SQLite). Запрос без `user_id` невозможен по сигнатуре (INV-10b).
- Файлы на юзера: `secrets/<user_id>.session` (u1 — прежний `secrets/nod.session`), `secrets/google_token_<user_id>.json` (u1 — прежний путь). Папка памяти на Диске — у каждого своя.
- Привязки: очки — `pairs.user_id` (код сопряжения подтверждается со страницы телефона этого юзера; INV-10d: без сопряжения — ни одного события); страница телефона — `phone_sessions.user_id`; бот — `/start` от Telegram-аккаунта с `tg_user_id` юзера → `users.bot_chat_id`. Новый юзер: `/start` в боте от неизвестного `tg_user_id` → создаётся `users` (pending) → бот присылает одноразовую ссылку на страницу телефона → Onb1 подключение Telegram; вход аккаунтом с другим `tg_user_id` — отказ.
- WS: соединение знает свой `user_id` из токена сопряжения; рассылка (`_send_all`) — только соединениям этого юзера.
- Лимит расхода (F25-3): учёт токенов по `user_id` за местный день; превышение → `status.agent = 'resting'` (новое значение), очки S21, бот — фраза по ключу.

### F33 — языки
- `users.ui_lang` (`ru`/`en`), `users.reader_langs` (JSON-список, по умолчанию `[ui_lang]` + языки исходящих за 7 дней). Таблица `chats(user_id, chat_id, thread_lang, PRIMARY KEY(user_id, chat_id))` — кэш детекта.
- В каждый вызов модели, который пишет текст для юзера или собеседника, код передаёт `LangCtx {ui_lang, reader_langs, thread_lang, need_translation}`; `need_translation = thread_lang ∉ reader_langs` (решает код, не модель).
- `Card` + `translation?: string` (перевод входящего на `ui_lang`, только при `need_translation`) и `reply_translation?: string` (перевод черновика для юзера; **уходит только оригинал**, INV-8 про оригинал). `gist`/`proposal` — на `ui_lang`, но цитаты собеседника в них не переводятся, если язык в `reader_langs`.
- Все тексты бота и страниц — по ключам (`t(lang, key)`, `phone_text.py`, `copy.ts`); линтер литералов и паритет ru/en — в быстрых тестах.

### F27 — приватность
- `users.privacy_mode` ∈ `all` / `all_except` / `only_selected` / `helmi_folder`. Таблица `privacy_rules(id, user_id, kind 'folder'|'chat', tg_id INTEGER, effect 'allow'|'deny', title)` (заменяет `chat_rules`; миграция: blocklist → `deny`, allowlist групп → `allow`).
- Отсечка — первая строка обработчика нового сообщения Telethon, до ИИ, БД (кроме счётчика) и логов. Каналы, боты, архив — всегда нет.
- `read_counters(user_id, chat_id, day, count, last_at)` — только числа; неразрешённый чат не пишется вовсе («не читается · 0» строит страница по правилам).
- REST (`/m/api`, cookie сессии): `GET /privacy` → `{mode, rules[]}`; `POST /privacy` `{mode, rules[]}` → 204, применяется к следующему сообщению; `GET /privacy/folders` → папки Telegram юзера `{id, title, chats}`; `GET /privacy/seen?day=YYYY-MM-DD` → `{chats:[{chat_id, title, count, readable}], open_texts}`; `POST /chats/{chat_id}/stop-reading` → 204: правило `deny` + стирание `memory_facts` этого чата + строки этих фактов в документах на Диске (решение Илиана 27.11) + закрытие открытых карточек чата.
- WS: `privacy.changed {mode}`; клиент → сервер `chat.stop_reading {card_id}` (из меню карточки на очках) → тот же эффект.

### F26а — режим без очков (бот)
- Таблица `bot_cards(user_id, card_id, tg_message_id, state, PRIMARY KEY(user_id, card_id))`.
- Карточка → сообщение бота: кто, суть, полный текст ответа, inline-кнопки `send:{card}:{sig}`, `edit:{card}:{sig}`, `skip:{card}:{sig}`, `stop:{chat}:{sig}` («Больше не читать»). `sig` = первые 16 hex HMAC-SHA256(ключ из `settings`, `user_id|card_id|action`). Чужая/старая подпись или чужой `from.id` → `answerCallbackQuery` с отказом, ноль записей (INV-10c).
- `send` → то же `approve`, что тап на очках (очередь, окно отмены сервера); сообщение «Отправлю через 5…» с `undo:{card}:{sig}`, обновление раз в секунду; затем чек отдельным сообщением. `edit` → бот ждёт текст или голосовое → новый черновик → снова кнопки.
- Одна поверхность: если у юзера открыто WS-соединение очков — карточка в бот не идёт (настройка `prefs.duplicate_to_bot`, по умолчанию выкл).

### F28 — группы (контракт, работа — B3)
- `GroupDigest(id, user_id, chat_id, period_start, summary /*48 ч*/, mentions_count)`; WS `group.digest {chat_id, title, line, mentions}`; ответ в группу — `reply_to_msg_id` в действии `tg.send`, чек показывает группу и сообщение.

### Очки — новые события (glasses-ui, B2)
- S20 сопряжение: до сопряжения экран «Введи код на телефоне» + 6 цифр (код как сейчас `pairs.code`).
- S21 лимит: `status.agent = 'resting'` → «Helmi отдыхает до завтра» (персонаж Почтальон `sleep` — после pixel-artist; до него текст).
- Меню карточки: пункт «Больше не читать этот чат» → WS `chat.stop_reading {card_id}`.

### v3 B — добавлено при реализации (27.11, ночь)
- F33: `users.reader_langs` (NULL = автоматически: ui_lang + языки своих исходящих за 7 дней; выбор на телефоне — явный, обучение его не меняет); таблица `own_langs(user_id, lang, day)` — только код языка и день; `chats(user_id, chat_id, thread_lang)`. REST: `GET /m/api/reader_langs` → `{langs, auto}`, `PUT|POST /m/api/reader_langs {langs}`. `Card` + `translation?`, `reply_translation?`, `thread_lang?` (из памяти, не из БД).
- F27: `privacy_rules(id, user_id, kind, ref, tg_id, effect, title)` — `ref` = id папки или ключ чата (сохраняет `@username`); `read_counters` + `title` (имя чата для страницы, не текст). `Hub.stop_reading(chat_id, title, usernames)` — одна точка для очков, телефона и бота.
- F28: `group_digests` (summary 48 ч), дело `gd-<chat_id>` во Входящих; настройки `NOD_GROUP_DIGEST_HOURS`, `NOD_GROUP_MAX_MEMBERS`; действие ответа — `tg.send_message` с `reply_to` (= `reply_to_msg_id` контракта).
- F26а: `stop:{card}:{sig}` вместо `stop:{chat}:{sig}`; ключ подписи `NOD_BOT_CALLBACK_SECRET` или файл `backend/data/bot_callback.key`; таблицы `bot_cards` нет (ожидание «Изменить» в памяти).
- F25: таблица `spend(user_id, day, tokens)`, `NOD_SPEND_LIMIT_TOKENS_DAY`; `pairs.user_id` может быть NULL до подтверждения кода; новый пользователь — `privacy_mode='only_selected'`.
- `AgentTile.character?: string` — ключ героя из `persona.avatar.key` (`avatar.kind='hero'`); нет поля — персонаж по типу агента (id/icon_key). `GET /m/characters/{key}.png?size=64|96|128` (по умолчанию 96; ключ — из белого списка, иначе 404).
- `AgentTile.avatar?: { kind: 'hero'|'built', key?: string, parts?: Record<string,string>, seed: number }` (F31b-1) — `persona.avatar` как есть; собранное лицо очки рисуют через `GET /api/characters/built.png?parts=…&size=…`, при ошибке — герой по `icon_key`. Нет поля — персонажа решает тип агента.
