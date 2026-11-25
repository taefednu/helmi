import { TIMERS, type PreviewScreen } from '../config'
import type { AppEvent } from '../state/events'
import { seed, seedItems } from './seed'

/** Экран, с которого стартует preview. pairing не достижим событиями: берётся из initialState. */
export const previewStart = (screen: PreviewScreen): 'idle' | 'pairing' =>
  screen === 'pairing' ? 'pairing' : 'idle'

const swipe = (n: number): AppEvent[] =>
  Array.from({ length: n }, () => ({ kind: 'gesture', gesture: 'swipe_down' }))

/** S7 нужного состояния: S6 агента, свайпы до дела, тап. Агент и позиция — из seedItems (порядок S6: needs_you, failed, waiting, done). */
function itemEvents(
  screen: 'item_needs_you' | 'item_waiting' | 'item_done' | 'item_failed',
  now: Date,
): AppEvent[] {
  const target = {
    item_needs_you: ['errands', 0],
    item_waiting: ['errands', 1],
    item_done: ['errands', 2],
    item_failed: ['clients', 1],
  } as const
  const [agentId, at] = target[screen]
  return [
    { kind: 'items', items: seedItems(now) },
    { kind: 'open_agent', agentId },
    ...swipe(at),
    { kind: 'gesture', gesture: 'tap' },
  ]
}

/** События, которыми настоящая машина приходит на нужный экран (для скриншотов симулятора). */
export function previewEvents(screen: PreviewScreen, now: Date): AppEvent[] {
  const s = seed(now)
  const queue: AppEvent = { kind: 'queue', queue: [s.incoming, ...s.queue] }
  const id = s.incoming.id
  const server = (event: Extract<AppEvent, { kind: 'server' }>['event']): AppEvent => ({
    kind: 'server',
    event,
  })
  switch (screen) {
    case 'listening':
      return [
        queue,
        { kind: 'gesture', gesture: 'long_press' },
        ...[0.2, 0.6, 0.4].map((level): AppEvent => ({ kind: 'audio_level', level })),
      ]
    case 'thinking':
      return [
        queue,
        server({ type: 'card.thinking', payload: { card_id: id, from: s.incoming.from } }),
        ...s.incomingSteps.map((text) =>
          server({ type: 'agent.step', payload: { card_id: id, text } }),
        ),
      ]
    case 'failed':
      return [
        queue,
        server({ type: 'card.failed', payload: { card_id: id, error: s.failedReason } }),
      ]
    case 'done':
      return [
        queue,
        server({ type: 'card.done', payload: { card_id: id, summary: s.doneSummary } }),
      ]
    case 'sending':
      return [
        queue,
        { kind: 'gesture', gesture: 'tap' }, // открыть карточку
        { kind: 'gesture', gesture: 'tap' }, // approve → SENDING
        server({
          type: 'card.update',
          payload: { ...s.incoming, status: 'approved', undo_ms: TIMERS.mockUndoMs },
        }),
      ]
    case 'undoing':
      return [
        queue,
        { kind: 'gesture', gesture: 'tap' }, // открыть карточку
        { kind: 'gesture', gesture: 'tap' }, // approve → SENDING
        server({
          type: 'card.update',
          payload: { ...s.incoming, status: 'approved', undo_ms: TIMERS.mockUndoMs },
        }),
        { kind: 'gesture', gesture: 'tap' }, // undo → «Undoing…», ответа сервера нет
      ]
    case 'incoming':
      return [
        { kind: 'queue', queue: [] },
        server({
          type: 'status',
          payload: { ...s.status, incoming: 1, incoming_from: s.incoming.from },
        }),
      ]
    case 'catch_up':
      return [
        { kind: 'queue', queue: [s.catchUp] },
        { kind: 'gesture', gesture: 'tap' }, // открыть карточку
      ]
    case 'errands':
    case 'clients':
    case 'pitcher':
      return [
        { kind: 'items', items: seedItems(now) },
        { kind: 'open_agent', agentId: screen },
      ]
    case 'agent_empty':
      return [
        { kind: 'items', items: [] },
        { kind: 'open_agent', agentId: 'errands' },
      ]
    case 'item_needs_you':
    case 'item_waiting':
    case 'item_done':
    case 'item_failed':
      return itemEvents(screen, now)
    case 'offline':
      return [{ kind: 'connection', up: false }]
    case 'pairing':
      return [{ kind: 'pairing', ...s.pairing }]
  }
}

/** Микрофон для preview: скриншот LISTENING не должен открывать настоящий микрофон очков. */
export const previewMic = {
  start: (): Promise<boolean> => Promise.resolve(true),
  stop: (): Promise<void> => Promise.resolve(),
}

type Mic = typeof previewMic

/**
 * Mock- и replay-режим: бэкенд не слушает звук, а симулятор без микрофона отвечает start() = false.
 * Пробуем настоящий микрофон (уровень, кадры), но отказ не считаем ошибкой — иначе демо без
 * микрофона не пройти. В live отказ остаётся ошибкой (mic_failed).
 */
export const lenientMic = (mic: Mic): Mic => ({
  start: () => mic.start().then(() => true),
  stop: mic.stop,
})
