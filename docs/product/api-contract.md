# Nod — контракт плагин ↔ бэкенд (v0)

Единственный источник формата. Изменение контракта = задача, меняющая общую систему → ревью Opus после неё. Типы TS живут в `glasses/src/api/types.ts`, модели Pydantic — в `backend/nod/schemas.py`; они обязаны совпадать (тест на совпадение по JSON-фикстурам `docs/product/fixtures/*.json` — создать в фазе 0).

## Транспорт

- WebSocket `GET /ws?token=<pair_token>` — основной канал: сервер пушит события, клиент шлёт решения и аудио.
- REST `/api/*` — то же самое для отладки и тестов (curl) и фолбэк, если WS упал.
- JSON, `snake_case`, время — ISO-8601 с часовым поясом.
- CORS: разрешить origin симулятора и `*` в dev; preflight OPTIONS 204.

## Сущности

```ts
type CardStatus = 'thinking' | 'pending' | 'approved' | 'executing' | 'done' | 'failed' | 'skipped' | 'expired';

interface Card {
  id: string;                 // ulid
  status: CardStatus;
  created_at: string;
  source: 'incoming' | 'command' | 'proactive';
  from: string;               // ≤24, «Amal», «Igor (group)»
  gist: string;               // ≤90
  proposal: string;           // ≤40, глагол: «Reply + add to calendar»
  preview: string;            // ≤140, что именно уйдёт
  actions: Action[];          // для исполнителя; очки показывают только количество
  queue_pos?: number;         // 1-based, заполняет сервер при отдаче очереди
  queue_total?: number;
}

type Action =
  | { kind: 'tg.send_message'; chat_id: string; chat_title: string; text: string; reply_to?: number }
  | { kind: 'tg.send_link'; chat_id: string; chat_title: string; url: string; text?: string }
  | { kind: 'cal.create_event'; title: string; start: string; end: string; attendees?: string[] }
  | { kind: 'reminder.create'; text: string; at: string };   // stretch

interface AgentStep { card_id: string; text: string }          // ≤32, «checking calendar»

interface Status {
  agent: 'live' | 'paused';
  mode: 'mock' | 'live' | 'replay';
  waiting: number;
  done_today: number;
  integrations: { telegram: 'ok' | 'down'; calendar: 'ok' | 'down'; stt: 'ok' | 'down' };
}
```

## Сервер → клиент (WS)

| type | payload | когда |
|---|---|---|
| `hello` | `{ status: Status, queue: Card[] }` | сразу после подключения и после переподключения |
| `status` | `Status` | изменился счётчик/режим/интеграция |
| `card.thinking` | `{ card_id, from }` | агент начал разбирать |
| `agent.step` | `AgentStep` | шаг агента (для экрана THINKING) |
| `card.new` | `Card` | карточка готова (`pending`) |
| `card.update` | `Card` | правка голосом, смена статуса |
| `card.done` | `{ card_id, summary: string[] }` | исполнено, строки для экрана DONE |
| `card.failed` | `{ card_id, error: string }` | короткая причина ≤40 |
| `error` | `{ code, message }` | ошибка протокола |

## Клиент → сервер (WS)

| type | payload |
|---|---|
| `card.decide` | `{ card_id, decision: 'approve' \| 'skip' }` |
| `audio.start` | `{ purpose: 'command' \| 'edit', card_id?: string, sample_rate: 16000 }` |
| бинарный кадр | PCM s16le mono 16 кГц, как пришло из `event.audioEvent.audioPcm` |
| `audio.end` | `{}` |
| `agent.set` | `{ state: 'live' \| 'paused' }` |
| `queue.clear` | `{}` |
| `ping` | `{}` (каждые 15 с; сервер отвечает `pong`) |

## REST

| Метод | Путь | Что |
|---|---|---|
| GET | `/api/health` | `{ ok: true, mode }` |
| GET | `/api/status` | `Status` |
| GET | `/api/queue` | `Card[]` (pending + thinking) |
| POST | `/api/cards/{id}/approve` | → 202, дальше `card.done` |
| POST | `/api/cards/{id}/skip` | → 200 |
| POST | `/api/command` | `{ text }` — команда текстом (для тестов без микрофона) |
| POST | `/api/dev/inject` | `{ chat, text \| voice_fixture }` — только `live`-dev и `replay`: сымитировать входящее |
| POST | `/api/pair` | `{ code }` → `{ token }` |

## Идемпотентность и гонки

- `approve` дважды → второй раз 200 без повторного выполнения (статус уже не `pending`).
- Карточка `pending` старше 2 часов → `expired`, исполнять нельзя.
- Если клиент отключился посреди `executing` — исполнение продолжается, результат придёт в `hello` после переподключения.
