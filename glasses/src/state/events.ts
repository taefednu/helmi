import type { Card, DraftAnswer, Item, Receipt, ServerEvent } from '../api/types'

/** Пункты контекстного меню (glasses-ux.md §Контекстное меню). ID для SDK — в описании меню в ui/. */
export type MenuAction =
  | 'command'
  | 'pause'
  | 'resume'
  | 'clear'
  | 'refresh'
  | 'look'
  | 'split'
  | 'importance'
  | 'people'
  | 'stop_reading'

/** Всё, что меняет состояние очков. Жесты уже нормализованы из событий SDK (input/). */
export type AppEvent =
  | {
      kind: 'gesture'
      gesture: 'tap' | 'double_tap' | 'swipe_up' | 'swipe_down' | 'long_press' | 'long_release'
    }
  | { kind: 'menu'; action: MenuAction }
  | { kind: 'server'; event: ServerEvent }
  | { kind: 'connection'; up: boolean }
  | { kind: 'queue'; queue: Card[] }
  | { kind: 'pairing'; code: string | null; url: string } // live: нет токена или 401 → экран PAIRING
  | { kind: 'audio_level'; level: number } // 0..1, для индикатора в LISTENING
  | { kind: 'tick'; elapsedMs: number } // таймеры экранов: DONE ~1 с, THINKING 15 с, запись 20 с
  | { kind: 'background' } // плагин ушёл с переднего плана: запись микрофона надо оборвать
  | { kind: 'item_act_failed'; itemId: string } // item.act не ушёл (нет связи)
  | { kind: 'decide_failed'; cardId: string; decision: 'approve' | 'skip' | 'undo' | 'retry' } // api.decide отклонён
  | { kind: 'mic_failed' } // микрофон не стартовал
  | { kind: 'restored'; snapshot: unknown } // снимок из localStorage при старте
  | { kind: 'items'; items: Item[] } // дела агентов (S6/S7): моки и preview; на проводе — hello.items и item.upsert
  | { kind: 'receipt'; receipt: Receipt } // S8: чек получен
  | { kind: 'receipt_failed'; id: string } // S8: чека нет (404) или сеть
  | { kind: 'open_agent'; agentId: string } // S1 → S6; пока вход из `?preview=` и тестов

/** Побочные эффекты: машина состояний их только возвращает, исполняет main.ts. */
export type Effect =
  | {
      kind: 'decide'
      cardId: string
      decision: 'approve' | 'skip' | 'undo' | 'retry'
      version: number
    }
  | { kind: 'item_act'; itemId: string } // S7 ▶ без карточки: item.act
  | { kind: 'item_dismiss'; itemId: string } // S7 заметка, тап «Понял»: item.dismiss
  | { kind: 'fetch_receipt'; id: string } // S8: GET /api/receipts/{id}
  | { kind: 'look'; cardId: string; version: number } // «Show photo to AI»: card.look
  | { kind: 'split'; cardId: string; version: number } // «Split»: card.decide split
  | { kind: 'stop_reading'; cardId: string } // «Больше не читать этот чат»: chat.stop_reading
  | { kind: 'agent'; state: 'live' | 'paused' }
  | { kind: 'clear_queue' }
  | { kind: 'fetch_queue' }
  | {
      kind: 'mic'
      on: boolean
      purpose?: 'command' | 'edit' | 'agent'
      cardId?: string
      agentId?: string // purpose 'agent': удержание на S6/S7, дело в itemId
      itemId?: string
      context?: string // purpose 'command': 'home' → создать агента, id агента → править
    }
  | { kind: 'agent_create'; draftId: string; answers?: DraftAnswer[] } // тап на S11: agent.create
  | { kind: 'mic_cancel' }
  | { kind: 'shutdown' } // shutDownPageContainer(1), только на IDLE
  | { kind: 'persist' }
