import { describe, expect, it, vi } from 'vitest'
import { createApp, type AppDeps } from './app'
import type { NodApi } from './api/client'
import { seed } from './mocks/seed'

function fakes() {
  const api = {
    connect: vi.fn(() => () => undefined),
    fetchQueue: vi.fn(() => Promise.resolve([])),
    decide: vi.fn(() => Promise.resolve()),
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
    expect(d.api.decide).toHaveBeenCalledWith(app.state().cardId, 'approve')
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
