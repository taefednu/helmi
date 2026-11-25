import { describe, expect, it, vi } from 'vitest'
import { createApp, type AppDeps } from './app'
import type { NodApi } from './api/client'
import { EXIT_GUARD_MS } from './config'
import { seed } from './mocks/seed'

function fakes() {
  const api = {
    connect: vi.fn(() => () => undefined),
    fetchQueue: vi.fn(() => Promise.resolve([])),
    decide: vi.fn(() => Promise.resolve()),
    look: vi.fn(() => Promise.resolve()),
    split: vi.fn(() => Promise.resolve()),
    setAgent: vi.fn(() => Promise.resolve()),
    clearQueue: vi.fn(() => Promise.resolve()),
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
    render: vi.fn(() => Promise.resolve()),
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
      expect.objectContaining({ version: 1, queue: app.state().queue }),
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
  })

  it('start restores, connects and renders', async () => {
    const d = fakes()
    await createApp(d).start()
    expect(d.api.connect).toHaveBeenCalledTimes(1)
    expect(d.render).toHaveBeenCalled()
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
})
