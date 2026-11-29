import { TIMERS, config } from '../config'
import { copy } from '../copy'
import { BUDGET, fit } from '../lib/budget'
import {
  seed,
  seedAgentCards,
  seedAgentDraft,
  seedAgents,
  seedEditToast,
  seedItems,
  seedReceipts,
} from '../mocks/seed'
import type { NodApi } from './client'
import {
  PHOTO_UNAVAILABLE,
  SPLIT_UNAVAILABLE,
  type Card,
  type ServerEvent,
  type Status,
} from './types'

export interface Scheduler {
  /** Запустить fn через ms (реальное время, не clock.now()); вернуть отмену. */
  after(fn: () => void, ms: number): () => void
}

const realScheduler: Scheduler = {
  after(fn, ms) {
    const h = setTimeout(fn, ms)
    return () => clearTimeout(h)
  },
}

export interface MockOptions {
  scheduler?: Scheduler
  /** Стартовая очередь; по умолчанию seed().queue. */
  queue?: Card[]
  /** Пауза до сценарной карточки после connect. */
  introMs?: number
  /** Пауза между событиями сценария и до card.done. */
  stepMs?: number
}

/**
 * Mock-клиент. Оффлайн для тестов и verifier: `api.setOnline(false)` → onConnection(false),
 * события не доходят (состояние «сервера» живёт); `setOnline(true)` → onConnection(true) + свежий hello.
 */
export type MockApi = NodApi & { setOnline(up: boolean): void }

export function createMockApi(opts: MockOptions = {}): MockApi {
  const sched = opts.scheduler ?? realScheduler
  const introMs = opts.introMs ?? 3000
  const stepMs = opts.stepMs ?? 600
  const data = seed()
  const cards = new Map<string, Card>(
    [...(opts.queue ?? data.queue), ...(opts.queue ? [] : seedAgentCards())].map((c) => [c.id, c]),
  )
  const receipts = new Map(seedReceipts().map((r) => [r.id, r]))
  let doneToday = 0
  let agent: Status['agent'] = 'live'
  let online = true
  let sink: ((e: ServerEvent) => void) | null = null
  let onConn: ((up: boolean) => void) | null = null
  let rec: {
    purpose: 'command' | 'edit' | 'agent'
    cardId?: string
    itemId?: string
    context?: string
    frames: number
  } | null = null
  // Плитки живут здесь, чтобы созданный голосом агент появился в `agents`, как у сервера.
  let tiles = seedAgents()
  let runSeq = 0
  const cancels = new Set<() => void>()
  /** Окно отмены по карточке: пока оно открыто, card.done не придёт. */
  const windows = new Map<string, () => void>()

  const queue = (): Card[] => {
    const q = [...cards.values()].filter((c) => c.status === 'pending' || c.status === 'thinking')
    return q.map((c, i) => ({ ...c, queue_pos: i + 1, queue_total: q.length }))
  }
  const status = (): Status => ({
    ...data.status,
    agent,
    waiting: [...cards.values()].filter(
      (c) => c.status === 'pending' && (c.agent_id ?? 'inbox') === 'inbox',
    ).length,
    done_today: doneToday,
  })

  const emitStatus = (): void => emit({ type: 'status', payload: status() })

  /** Применить событие к «серверному» состоянию и отдать клиенту. */
  const emit = (e: ServerEvent): void => {
    if (e.type === 'card.thinking') {
      if (!cards.has(e.payload.card_id))
        cards.set(e.payload.card_id, {
          id: e.payload.card_id,
          version: 1,
          status: 'thinking',
          created_at: data.incoming.created_at,
          source: 'command',
          from: e.payload.from,
          gist: '',
          proposal: '',
          preview: '',
          actions: [],
        })
    } else if (e.type === 'card.new' || e.type === 'card.update') {
      cards.set(e.payload.id, e.payload)
    } else if (e.type === 'card.done') {
      cards.delete(e.payload.card_id)
      doneToday++
    }
    if (online) sink?.(e)
    if (e.type === 'card.new') emitStatus()
  }
  const play = (events: ServerEvent[], delay: number): void => {
    events.forEach((e, i) => {
      const cancel = sched.after(
        () => {
          cancels.delete(cancel)
          emit(e)
        },
        delay + i * stepMs,
      )
      cancels.add(cancel)
    })
  }
  const later = (fn: () => void, ms: number): void => {
    const cancel = sched.after(() => {
      cancels.delete(cancel)
      fn()
    }, ms)
    cancels.add(cancel)
  }

  const thinking = (id: string, from: string, steps: string[]): ServerEvent[] => [
    { type: 'card.thinking', payload: { card_id: id, from } },
    ...steps.map((text): ServerEvent => ({ type: 'agent.step', payload: { card_id: id, text } })),
  ]

  const summary = (c: Card): string[] =>
    c.actions.slice(0, 3).map((a) => {
      switch (a.kind) {
        case 'tg.send_message':
        case 'tg.send_link':
          return copy.done.sentTo(a.chat_title)
        case 'gmail.send':
          return copy.done.sentTo(a.to_email) // ≤ 8 + 24 = 32 = BUDGET.step
        case 'cal.create_event':
          return copy.done.event(a.title)
        case 'reminder.create':
          return fit(a.text, BUDGET.step)
      }
    })

  const hello = (): ServerEvent => ({
    type: 'hello',
    payload: {
      status: status(),
      queue: queue(),
      recent: [],
      now: config.demoNow.toISOString(),
      agents: tiles,
      items: seedItems(),
    },
  })

  return {
    connect(onEvent, onConnection) {
      sink = onEvent
      onConn = onConnection
      online = true
      onConnection(true)
      onEvent(hello())
      const inc = data.incoming
      play(
        [...thinking(inc.id, inc.from, data.incomingSteps), { type: 'card.new', payload: inc }],
        introMs,
      )
      return () => {
        for (const c of cancels) c()
        cancels.clear()
        windows.clear()
        sink = null
        onConn = null
      }
    },

    fetchQueue: () => Promise.resolve(queue()),

    decide(cardId, decision) {
      const c = cards.get(cardId)
      if (decision === 'undo') {
        const cancel = windows.get(cardId)
        if (c?.status !== 'approved' || !cancel) return Promise.resolve() // окно кончилось
        cancel()
        cancels.delete(cancel)
        windows.delete(cardId)
        const rest = { ...c, undo_ms: undefined }
        emit({
          type: 'card.update',
          payload: { ...rest, status: 'pending', version: c.version + 1 },
        })
        emitStatus()
        return Promise.resolve()
      }
      if (decision === 'retry' || c?.status !== 'pending') return Promise.resolve() // идемпотентно; сбоев в mock нет
      if (decision === 'skip') {
        cards.delete(cardId)
        emitStatus()
      } else {
        emit({
          type: 'card.update',
          payload: { ...c, status: 'approved', undo_ms: TIMERS.mockUndoMs },
        })
        emitStatus()
        const cancel = sched.after(() => {
          windows.delete(cardId)
          cancels.delete(cancel)
          emit({ type: 'card.update', payload: { ...c, status: 'executing' } })
          later(() => {
            emit({ type: 'card.done', payload: { card_id: cardId, summary: summary(c) } })
            emitStatus()
          }, stepMs)
        }, TIMERS.mockUndoMs)
        windows.set(cardId, cancel)
        cancels.add(cancel)
      }
      return Promise.resolve()
    },

    look(cardId, version) {
      const c = cards.get(cardId)
      if (c?.status !== 'pending' || c.has_photo !== true) {
        emit({ type: 'error', payload: { code: 'bad_request', message: PHOTO_UNAVAILABLE } })
        return Promise.resolve()
      }
      if (c.version !== version) {
        emit({ type: 'error', payload: { code: 'stale_card', message: 'stale card' } })
        emit({ type: 'card.update', payload: c })
        return Promise.resolve()
      }
      // Как сервер: thinking (version+1), затем pending с новым черновиком (version+1).
      emit({ type: 'card.update', payload: { ...c, status: 'thinking', version: c.version + 1 } })
      const looked: Card = {
        ...c,
        version: c.version + 2,
        preview: data.lookedReply,
        actions: c.actions.map((a) =>
          a.kind === 'tg.send_message' ? { ...a, text: data.lookedReply } : a,
        ),
      }
      play(
        [
          ...data.lookSteps.map((text): ServerEvent => ({
            type: 'agent.step',
            payload: { card_id: c.id, text },
          })),
          { type: 'card.update', payload: looked },
        ],
        stepMs,
      )
      return Promise.resolve()
    },

    stopReading(cardId) {
      const c = cards.get(cardId)
      if (c)
        emit({ type: 'card.update', payload: { ...c, status: 'skipped', version: c.version + 1 } })
      return Promise.resolve()
    },

    split(cardId, version) {
      const c = cards.get(cardId)
      if (c?.status !== 'pending' || (c.parts ?? 1) < 2) {
        emit({ type: 'error', payload: { code: 'bad_request', message: SPLIT_UNAVAILABLE } })
        return Promise.resolve()
      }
      if (c.version !== version) {
        emit({ type: 'error', payload: { code: 'stale_card', message: 'stale card' } })
        emit({ type: 'card.update', payload: c })
        return Promise.resolve()
      }
      // Как сервер: исходная skipped (version+1), затем по карточке на сообщение серии.
      emit({ type: 'card.update', payload: { ...c, status: 'skipped', version: c.version + 1 } })
      play(
        data.splitGists.slice(0, c.parts).map((gist, i): ServerEvent => ({
          type: 'card.new',
          payload: {
            ...c,
            parts: undefined,
            id: `${c.id}-${i + 1}`,
            version: 1,
            created_at: config.demoNow.toISOString(),
            gist,
          },
        })),
        stepMs,
      )
      return Promise.resolve()
    },

    itemDismiss(itemId) {
      const it = seedItems().find((i) => i.id === itemId)
      if (it) play([{ type: 'item.upsert', payload: { ...it, state: 'done' } }], stepMs)
      return Promise.resolve()
    },

    itemAct(itemId) {
      // Как бэкенд: агент готовит карточку (card.new), дело становится needs_you с card_id (item.upsert).
      const it = seedItems().find((i) => i.id === itemId)
      const tpl = seedAgentCards()[0]
      if (!it || !tpl) return Promise.resolve()
      const card: Card = { ...tpl, id: `${itemId}-card`, from: it.with ?? tpl.from }
      play(
        [
          { type: 'card.new', payload: card },
          { type: 'item.upsert', payload: { ...it, state: 'needs_you', card_id: card.id } },
        ],
        stepMs,
      )
      return Promise.resolve()
    },

    receipt(id) {
      const r = receipts.get(id)
      return r ? Promise.resolve(r) : Promise.reject(new Error('unknown_receipt'))
    },

    clientState: () => undefined,

    setAgent(state) {
      agent = state
      emitStatus()
      return Promise.resolve()
    },

    clearQueue() {
      for (const [id, c] of cards)
        if (c.status === 'pending' || c.status === 'thinking') cards.delete(id)
      emitStatus()
      return Promise.resolve()
    },

    audioStart(purpose, cardId, agent, context) {
      rec = { purpose, cardId, itemId: agent?.itemId, context, frames: 0 }
    },

    agentCreate(draftId) {
      const draft = seedAgentDraft()
      if (draftId !== draft.draft_id) {
        emit({ type: 'error', payload: { code: 'unknown_draft', message: 'unknown draft' } })
        return Promise.resolve()
      }
      // Агент с тем же именем уже есть (mock): остаётся его id и дела, плитка обновляется на месте.
      const same = tiles.find((a) => a.name === draft.spec.name)
      const tile = {
        id: same?.id ?? `voice-${tiles.length + 1}`,
        name: draft.spec.name,
        icon_key: draft.spec.icon_key,
        line: same?.line ?? '',
        needs_you: same?.needs_you ?? 0,
        display_mode: draft.spec.display_mode,
      }
      tiles = same ? tiles.map((a) => (a === same ? tile : a)) : [...tiles, tile]
      play(
        [
          { type: 'agent.created', payload: { agent_id: tile.id } },
          { type: 'agents', payload: { agents: tiles } },
        ],
        stepMs,
      )
      return Promise.resolve()
    },
    audioFrame() {
      if (rec) rec.frames++
    },
    audioEnd() {
      const r = rec
      rec = null
      if (!r) return
      // Кадров могло не быть (симулятор без микрофона) — mock всё равно отвечает.
      if (r.purpose === 'command' && r.context === 'home') {
        play([{ type: 'agent.draft', payload: seedAgentDraft() }], stepMs)
        return
      }
      if (r.purpose === 'command' && r.context !== undefined) {
        const id = r.context
        if (!tiles.some((a) => a.id === id)) {
          emit({ type: 'error', payload: { code: 'unknown_agent', message: 'unknown agent' } })
          return
        }
        play(
          [
            {
              type: 'agent.edited',
              payload: { agent_id: id, history_id: `h-${++runSeq}`, toast: seedEditToast() },
            },
          ],
          stepMs,
        )
        return
      }
      if (r.purpose === 'command') {
        const run = ++runSeq
        const fresh = data.commands.map((c) => ({ ...c, id: `${c.id}-${run}` }))
        const first = fresh[0]
        if (!first) return
        play(
          [
            ...thinking(first.id, data.commandFrom, data.commandSteps),
            ...fresh.map((c): ServerEvent => ({ type: 'card.new', payload: c })),
          ],
          stepMs,
        )
        return
      }
      if (r.purpose === 'agent') {
        // Как бэкенд: шаги агента, потом item.upsert дела (F7-4 «сказать иначе»).
        const it = seedItems().find((i) => i.id === r.itemId)
        if (!it) {
          emit({ type: 'error', payload: { code: 'bad_request', message: 'item_id required' } })
          return
        }
        play(
          [
            ...data.editSteps.map((text): ServerEvent => ({
              type: 'agent.step',
              payload: { card_id: it.id, text },
            })),
            { type: 'item.upsert', payload: { ...it, state: 'needs_you' } },
          ],
          stepMs,
        )
        return
      }
      const c = r.cardId ? cards.get(r.cardId) : undefined
      if (c?.status !== 'pending') {
        emit({ type: 'error', payload: { code: 'unknown_card', message: 'Card is not pending' } })
        return
      }
      const edited: Card = {
        ...c,
        preview: data.editedReply,
        actions: c.actions.map((a) =>
          a.kind === 'tg.send_message' ? { ...a, text: data.editedReply } : a,
        ),
      }
      play(
        [...thinking(c.id, c.from, data.editSteps), { type: 'card.update', payload: edited }],
        stepMs,
      )
    },
    audioCancel() {
      rec = null
    },

    setOnline(up) {
      if (up === online) return
      online = up
      onConn?.(up)
      if (up) sink?.(hello())
    },
  }
}
