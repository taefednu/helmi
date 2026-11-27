import { APPROVE_GUARD_MS, TIMERS, type PreviewScreen } from '../config'
import type { Card } from '../api/types'
import { setLang } from '../copy'
import type { AppEvent } from '../state/events'
import { seed, seedAgentCards, seedAgentDraft, seedAgents, seedEditToast, seedItems } from './seed'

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

/** hello сервера CP2: плитки, дела и карточки агентов (то, что в mock отдаёт createMockApi). */
const helloEvent = (now: Date, agents: number, queue = false, lang?: 'en' | 'ru'): AppEvent => {
  if (lang) setLang(lang) // F21-1: mock-сид берёт язык из copy, плитки приходят уже на новом языке
  const s = seed(now)
  return {
    kind: 'server',
    event: {
      type: 'hello',
      payload: {
        status: lang ? { ...s.status, lang } : s.status,
        queue: queue ? [...seedAgentCards(now)] : [],
        recent: [],
        now: now.toISOString(),
        agents: seedAgents(now).slice(0, agents),
        items: seedItems(now),
      },
    },
  }
}
const tap: AppEvent = { kind: 'gesture', gesture: 'tap' }

/** События, которыми настоящая машина приходит на нужный экран (для скриншотов симулятора). */
export function previewEvents(screen: PreviewScreen, now: Date): AppEvent[] {
  const s = seed(now)
  const queue: AppEvent = { kind: 'queue', queue: [s.incoming, ...s.queue] }
  const id = s.incoming.id
  // Тап открывает первую карточку очереди (по created_at): окно отмены и отсчёт приходят для неё.
  const first = [s.incoming, ...s.queue].sort(
    (a, b) => Date.parse(a.created_at) - Date.parse(b.created_at),
  )[0] as Card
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
          payload: { ...first, status: 'approved', undo_ms: TIMERS.mockUndoMs },
        }),
      ]
    case 'undoing':
      return [
        queue,
        { kind: 'gesture', gesture: 'tap' }, // открыть карточку
        { kind: 'gesture', gesture: 'tap' }, // approve → SENDING
        server({
          type: 'card.update',
          payload: { ...first, status: 'approved', undo_ms: TIMERS.mockUndoMs },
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
        { kind: 'queue', queue: [s.catchUp, ...s.catchUpReview] },
        { kind: 'gesture', gesture: 'tap' }, // открыть карточку
      ]
    case 'home':
      return [helloEvent(now, 4)]
    case 'lang_en':
    case 'lang_ru': {
      // Сначала стартовый язык сборки (S1 «до»), затем событие смены: плитки и подписи на новом языке.
      const lang = screen === 'lang_en' ? 'en' : 'ru'
      return [helloEvent(now, 4), helloEvent(now, 4, false, lang)]
    }
    case 'home_more':
      return [helloEvent(now, 5)]
    case 'agent_card':
      return [helloEvent(now, 5, true), ...swipe(2), tap, ...swipe(2), tap] // Ещё → Дайджест: его карточка
    case 'more':
      return [helloEvent(now, 5), ...swipe(2), tap]
    case 'receipt': {
      return [
        helloEvent(now, 5),
        ...swipe(1),
        tap, // Поручения (S6)
        ...swipe(2),
        tap, // «Счёт от Sam» (S7)
        tap,
      ]
    }
    case 'undone': {
      const alina = seedAgentCards(now)[0]
      if (!alina) return []
      return [
        helloEvent(now, 5, true),
        ...swipe(1),
        tap, // Поручения (S6)
        tap, // дело Alina (S7)
        { kind: 'tick', elapsedMs: APPROVE_GUARD_MS },
        tap, // открыть карточку дела
        { kind: 'tick', elapsedMs: APPROVE_GUARD_MS },
        tap, // approve (текст короткий) → SENDING
        server({
          type: 'card.update',
          payload: { ...alina, status: 'approved', undo_ms: TIMERS.mockUndoMs },
        }),
        tap, // undo
        server({ type: 'card.update', payload: { ...alina, version: 2 } }),
      ]
    }
    case 'errands':
    case 'clients':
    case 'pitcher':
      return [
        { kind: 'items', items: seedItems(now) },
        { kind: 'open_agent', agentId: screen },
      ]
    case 'digest_compact':
      return [helloEvent(now, 5), { kind: 'open_agent', agentId: 'digest' }]
    case 'pitch_prompter':
    case 'pitch_prompter_next':
      return [
        helloEvent(now, 5),
        { kind: 'open_agent', agentId: 'pitcher' },
        ...swipe(2), // дело «Питч» — последнее: ранг done
        tap,
        ...(screen === 'pitch_prompter_next' ? swipe(1) : []),
      ]
    case 'new_agent':
    case 'new_agent_no_trial':
      return [
        helloEvent(now, 5),
        { kind: 'gesture', gesture: 'long_press' },
        { kind: 'gesture', gesture: 'long_release' },
        server({
          type: 'agent.draft',
          payload: seedAgentDraft(screen === 'new_agent_no_trial' ? 'telegram_off' : undefined),
        }),
      ]
    case 'remembered':
      return [
        helloEvent(now, 5),
        { kind: 'open_agent', agentId: 'clients' },
        { kind: 'gesture', gesture: 'long_press' },
        { kind: 'gesture', gesture: 'long_release' },
        server({
          type: 'agent.edited',
          payload: { agent_id: 'clients', history_id: 'seed-h1', toast: seedEditToast() },
        }),
      ]
    case 'inbox_empty':
      return [helloEvent(now, 4), { kind: 'items', items: [] }, tap] // плитка Входящих, очередь пуста
    case 'people':
      return [queue, tap, { kind: 'menu', action: 'people' }] // карточка → меню «По людям»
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
    case 'item_listening':
    case 'agent_thinking':
    case 'agent_slow': {
      const hold: AppEvent[] = [
        ...itemEvents('item_needs_you', now),
        { kind: 'gesture', gesture: 'long_press' },
      ]
      if (screen === 'item_listening')
        return [
          ...hold,
          ...[0.2, 0.6, 0.4].map((level): AppEvent => ({ kind: 'audio_level', level })),
        ]
      const item = seedItems(now)[0]
      const steps = s.incomingSteps.slice(0, 3).map((text): AppEvent => ({
        kind: 'server',
        event: { type: 'agent.step', payload: { card_id: item?.id ?? '', text } },
      }))
      return [
        ...hold,
        { kind: 'gesture', gesture: 'long_release' },
        ...steps,
        ...(screen === 'agent_slow'
          ? [{ kind: 'tick', elapsedMs: TIMERS.thinkingSlowMs } as AppEvent]
          : []),
      ]
    }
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
