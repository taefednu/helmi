import { describe, expect, it } from 'vitest'
import { createApp } from '../app'
import { initialState, reduce } from './machine'
import { copy } from '../copy'
import { pageFor } from '../ui/screens'
import type { NodApi } from '../api/client'
import { seed } from '../mocks/seed'

const text = (s: Parameters<typeof pageFor>[0]) =>
  pageFor(s)
    .containers.map((c) => c.content)
    .join('\n')

describe('S20 pairing without a backend', () => {
  const p = initialState('pairing')
  it('connection=false on S20 shows the offline state, not «enter the code»', () => {
    const s = reduce(p, { kind: 'connection', up: false }).state
    expect(s.screen).toBe('pairing')
    expect(text(s)).toContain(copy.offline.title)
    expect(text(s)).not.toContain(copy.pairing.ask)
  })
  it('a retry (code null) keeps offline; a real code brings the code back', () => {
    let s = reduce(p, { kind: 'connection', up: false }).state
    s = reduce(s, { kind: 'pairing', code: null, url: 'u' }).state
    expect(s.pairing.offline).toBe(true)
    s = reduce(s, { kind: 'pairing', code: '123456', url: 'u' }).state
    expect(s.pairing.offline).toBeUndefined()
    expect(text(s)).toContain(copy.pairing.ask)
  })
})

describe('rejected split (same path as look / agent.create)', () => {
  it('lands on S16 with the offline reason without waiting for the timeout', async () => {
    const api = {
      connect: () => () => undefined,
      fetchQueue: () => Promise.resolve([]),
      split: () => Promise.reject(new Error('offline')),
    } as unknown as NodApi
    const app = createApp({
      api,
      store: {
        load: () => Promise.resolve(null),
        loadToken: () => Promise.resolve(null),
        save: () => Promise.resolve(),
      },
      mic: { start: () => Promise.resolve(true), stop: () => Promise.resolve() },
      render: () => Promise.resolve(),
      shutdown: () => undefined,
      now: () => new Date('2026-11-26T10:00:00Z'),
    })
    await app.start()
    const c = seed().queue.find((x) => (x.parts ?? 1) >= 2)
    await app.dispatch({ kind: 'queue', queue: c ? [c] : [] })
    await app.dispatch({ kind: 'gesture', gesture: 'tap' })
    await app.dispatch({ kind: 'menu', action: 'split' })
    await new Promise((r) => setTimeout(r, 0))
    expect(app.state().screen).toBe('failed')
    expect(text(app.state())).toContain(copy.failed.offline)
  })
})
