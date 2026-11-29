import { describe, expect, it, vi } from 'vitest'
import { createApp, type AppDeps } from './app'
import type { NodApi } from './api/client'
import { APPROVE_GUARD_MS, EXIT_GUARD_MS } from './config'
import type { AppEvent } from './state/events'
import type { Snapshot } from './storage/store'
import { seed, seedItems } from './mocks/seed'
import { currentItem, type AppState } from './state/machine'

function fakes() {
  const api = {
    connect: vi.fn(() => () => undefined),
    fetchQueue: vi.fn(() => Promise.resolve([])),
    decide: vi.fn(() => Promise.resolve()),
    look: vi.fn(() => Promise.resolve()),
    split: vi.fn(() => Promise.resolve()),
    stopReading: vi.fn(() => Promise.resolve()),
    receipt: vi.fn(() => Promise.reject(new Error('offline'))),
    itemAct: vi.fn(() => Promise.resolve()),
    itemDismiss: vi.fn(() => Promise.resolve()),
    clientState: vi.fn(),
    setAgent: vi.fn(() => Promise.resolve()),
    clearQueue: vi.fn(() => Promise.resolve()),
    agentCreate: vi.fn(() => Promise.resolve()),
    audioStart: vi.fn(),
    audioFrame: vi.fn(),
    audioEnd: vi.fn(),
    audioCancel: vi.fn(),
  } satisfies NodApi
  const deps = {
    api,
    store: {
      load: vi.fn(() => Promise.resolve(null)),
      loadToken: vi.fn(() => Promise.resolve(null)),
      save: vi.fn(() => Promise.resolve()),
    },
    mic: { start: vi.fn(() => Promise.resolve(true)), stop: vi.fn(() => Promise.resolve()) },
    render: vi.fn<(s: AppState) => Promise<void>>(() => Promise.resolve()),
    shutdown: vi.fn(),
    now: () => new Date('2026-11-26T10:00:00Z'),
  } satisfies AppDeps
  return deps
}

const tap = { kind: 'gesture', gesture: 'tap' } as const
const dbl = { kind: 'gesture', gesture: 'double_tap' } as const

describe('createApp effects', () => {
  it('approve on a card calls api.decide once and persists', async () => {
    const d = fakes()
    const app = createApp(d)
    await app.start()
    await app.dispatch({ kind: 'queue', queue: seed().queue })
    await app.dispatch(tap) // IDLE → CARD
    expect(app.state().screen).toBe('card')
    d.store.save.mockClear()
    await app.dispatch(tap) // approve
    expect(d.api.decide).toHaveBeenCalledTimes(1)
    expect(d.api.decide).toHaveBeenCalledWith(app.state().cardId, 'approve', 1)
    expect(d.store.save).toHaveBeenCalled()
  })

  it('persist saves a versioned snapshot of the queue', async () => {
    const d = fakes()
    const app = createApp(d)
    await app.start()
    const queue = seed().queue
    await app.dispatch({ kind: 'queue', queue })
    expect(d.store.save).toHaveBeenCalledWith(
      expect.objectContaining({
        version: 1,
        // сырой текст входящих на диск не пишем (INV-5)
        queue: app.state().queue.map((c) => ({ ...c, incoming: undefined })),
      }),
    )
  })

  it('shutdown only on a double tap at IDLE', async () => {
    const d = fakes()
    const app = createApp(d)
    await app.start()
    await app.dispatch({ kind: 'queue', queue: seed().queue })
    await app.dispatch(tap) // CARD
    await app.dispatch(dbl) // skip, not exit
    expect(d.shutdown).not.toHaveBeenCalled()
    await app.dispatch({ kind: 'queue', queue: [] })
    expect(app.state().screen).toBe('idle')
    await app.dispatch({ kind: 'tick', elapsedMs: EXIT_GUARD_MS })
    await app.dispatch(dbl)
    expect(d.shutdown).toHaveBeenCalledTimes(1)
    expect(d.api.clientState).toHaveBeenCalledWith(false)
  })

  it('start restores, connects and renders', async () => {
    const d = fakes()
    await createApp(d).start()
    expect(d.api.connect).toHaveBeenCalledTimes(1)
    expect(d.render).toHaveBeenCalled()
  })
})

describe('restart (F2-10)', () => {
  /** Одно «хранилище» на два запуска: второй createApp читает то, что записал первый. */
  function shared() {
    let saved: Snapshot | null = null
    return (): AppDeps => ({
      ...fakes(),
      store: {
        load: () => Promise.resolve(saved),
        loadToken: () => Promise.resolve(null),
        save: (snap) => {
          saved = snap
          return Promise.resolve()
        },
      },
    })
  }
  const hello = (queue: ReturnType<typeof seed>['queue'], recent: object[] = []) =>
    ({
      kind: 'server',
      event: {
        type: 'hello',
        payload: { status: seed().status, queue, recent, now: '2026-11-26T10:00:00Z' },
      },
    }) as unknown as AppEvent

  async function approveAndRestart(mk: () => AppDeps) {
    const d1 = mk()
    const a1 = createApp(d1)
    await a1.start()
    await a1.dispatch({ kind: 'queue', queue: seed().queue })
    await a1.dispatch(tap) // CARD
    await a1.dispatch({ kind: 'tick', elapsedMs: APPROVE_GUARD_MS })
    await a1.dispatch(tap) // approve → approved
    const id = a1.state().cardId
    expect(a1.state().queue.find((c) => c.id === id)?.status).toBe('approved')
    const a2 = createApp(mk()) // WebView убит, плагин открыт заново
    await a2.start()
    return { a1, a2, id }
  }

  it('a card approved before the crash is still stored offline', async () => {
    const { a1, a2 } = await approveAndRestart(shared())
    expect(
      a2
        .state()
        .queue.map((c) => c.id)
        .sort(),
    ).toEqual(
      a1
        .state()
        .queue.map((c) => c.id)
        .sort(),
    )
  })

  it('hello after restart brings the result of a card approved before the crash', async () => {
    const { a1, a2, id } = await approveAndRestart(shared())
    const rest = a1.state().queue.filter((c) => c.id !== id)
    await a2.dispatch(
      hello(rest, [{ card_id: id, ok: true, summary: ['Sent to Sender'], error: '' }]),
    )
    expect(a2.state().screen).toBe('done')
  })
})

describe('Split effect', () => {
  it('menu split calls api.split with the card version', async () => {
    const d = fakes()
    const app = createApp(d)
    await app.start()
    const c = seed().queue.find((x) => (x.parts ?? 1) >= 2)
    await app.dispatch({ kind: 'queue', queue: c ? [c] : [] })
    await app.dispatch(tap)
    await app.dispatch({ kind: 'menu', action: 'split' })
    expect(d.api.split).toHaveBeenCalledWith(c?.id, c?.version)
    expect(app.state().screen).toBe('thinking')
  })
})

describe('Show photo to AI effect', () => {
  it('menu look calls api.look with the card version', async () => {
    const d = fakes()
    const app = createApp(d)
    await app.start()
    const c = seed().queue.find((x) => x.has_photo)
    await app.dispatch({ kind: 'queue', queue: c ? [c] : [] })
    await app.dispatch(tap)
    await app.dispatch({ kind: 'menu', action: 'look' })
    expect(d.api.look).toHaveBeenCalledWith(c?.id, c?.version)
    expect(app.state().screen).toBe('thinking')
  })
})

describe('createApp failures', () => {
  const flush = (): Promise<void> => new Promise((r) => setTimeout(r, 0))
  it('rejected decide puts the card back and shows FAILED', async () => {
    const d = fakes()
    d.api.decide.mockImplementation(() => Promise.reject(new Error('net')))
    const app = createApp(d)
    await app.start()
    await app.dispatch({ kind: 'queue', queue: seed().queue })
    await app.dispatch(tap)
    const id = app.state().cardId
    await app.dispatch(tap)
    await flush()
    expect(app.state().screen).toBe('failed')
    expect(app.state().queue.find((c) => c.id === id)?.status).toBe('pending')
  })
  it('mic.start() false cancels the audio stream and shows FAILED', async () => {
    const d = fakes()
    d.mic.start.mockImplementation(() => Promise.resolve(false))
    const app = createApp(d)
    await app.start()
    await app.dispatch({ kind: 'gesture', gesture: 'long_press' })
    await flush()
    expect(d.api.audioCancel).toHaveBeenCalledTimes(1)
    expect(app.state().screen).toBe('failed')
  })
  it('F18-1: LISTENING is rendered before the mic is asked to start', async () => {
    const d = fakes()
    const order: string[] = []
    d.render.mockImplementation((s) => {
      order.push('render:' + s.screen)
      return Promise.resolve()
    })
    d.mic.start.mockImplementation(() => {
      order.push('mic')
      return Promise.resolve(true)
    })
    const app = createApp(d)
    await app.start()
    order.length = 0
    await app.dispatch({ kind: 'gesture', gesture: 'long_press' })
    expect(order).toEqual(['render:listening', 'mic'])
  })

  it('hold inside an agent sends audio.start purpose agent with agent_id and item_id', async () => {
    const d = fakes()
    const app = createApp(d)
    await app.start()
    await app.dispatch({ kind: 'items', items: seedItems() })
    await app.dispatch({ kind: 'open_agent', agentId: 'errands' })
    await app.dispatch({ kind: 'gesture', gesture: 'long_press' })
    const id = currentItem(app.state())?.id
    expect(d.api.audioStart).toHaveBeenCalledWith(
      'agent',
      undefined,
      { agentId: 'errands', itemId: id },
      undefined,
    )
  })
})
