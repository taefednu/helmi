import { OsEventTypeList, type EvenHubEvent } from '@evenrealities/even_hub_sdk'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Card, Status } from '../api/types'
import {
  createStore,
  MAX_SNAPSHOT_BYTES,
  onLifecycle,
  SNAPSHOT_KEY,
  TOKEN_KEY,
  type Snapshot,
} from './store'

function fakeBridge(init: Record<string, string> = {}) {
  const data = new Map(Object.entries(init))
  return {
    data,
    getLocalStorage: async (k: string) => data.get(k) ?? '',
    setLocalStorage: async (k: string, v: string) => {
      data.set(k, v)
      return true
    },
  }
}

const card = (i: number, pad = 'x'): Card => ({
  id: `c${i}`,
  version: 1,
  status: 'pending',
  created_at: `2026-11-25T10:${String(i % 60).padStart(2, '0')}:00Z`,
  source: 'incoming',
  from: pad.repeat(24),
  gist: pad.repeat(90),
  proposal: pad.repeat(40),
  preview: pad.repeat(140),
  actions: [{ kind: 'reminder.create', text: pad.repeat(200), at: '2026-11-26T09:00:00Z' }],
})
const status: Status = {
  agent: 'live',
  mode: 'mock',
  waiting: 1,
  done_today: 0,
  incoming: 0,
  integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
}
const snap = (queue: Card[]): Snapshot => ({
  version: 1,
  savedAt: '2026-11-25T10:00:00Z',
  queue,
  status,
})

afterEach(() => vi.restoreAllMocks())

describe('store', () => {
  it('roundtrips snapshot and token', async () => {
    const s = createStore(fakeBridge())
    await s.save(snap([card(1)]))
    expect(await s.load()).toEqual(snap([card(1)]))
    await s.saveToken('tok')
    expect(await s.loadToken()).toBe('tok')
  })

  it('clearToken makes loadToken return null', async () => {
    const s = createStore(fakeBridge())
    await s.saveToken('tok')
    await s.clearToken()
    expect(await s.loadToken()).toBeNull()
  })

  it('returns null for missing keys', async () => {
    const s = createStore(fakeBridge())
    expect(await s.load()).toBeNull()
    expect(await s.loadToken()).toBeNull()
  })

  it.each([
    ['corrupt JSON', '{not json'],
    ['wrong version', JSON.stringify({ ...snap([]), version: 2 })],
    ['schema mismatch', JSON.stringify({ ...snap([]), queue: [{ id: 1 }] })],
  ])('returns null on %s', async (_n, raw) => {
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    const s = createStore(fakeBridge({ [SNAPSHOT_KEY]: raw }))
    expect(await s.load()).toBeNull()
  })

  it('never throws when storage throws, and logs no card text', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const boom = async () => {
      throw new Error('SECRET message text')
    }
    const s = createStore({ getLocalStorage: boom, setLocalStorage: boom })
    expect(await s.load()).toBeNull()
    expect(await s.loadToken()).toBeNull()
    await expect(s.save(snap([card(1)]))).resolves.toBeUndefined()
    await expect(s.saveToken('t')).resolves.toBeUndefined()
    expect(JSON.stringify(warn.mock.calls)).not.toContain('SECRET')
  })

  it('keeps newest cards that fit when oversized (emoji, max fields)', async () => {
    const b = fakeBridge()
    const s = createStore(b)
    const queue = Array.from({ length: 60 }, (_, i) => card(i, '😀'))
    await s.save(snap(queue))
    const raw = b.data.get(SNAPSHOT_KEY) ?? ''
    expect(new TextEncoder().encode(raw).length).toBeLessThanOrEqual(MAX_SNAPSHOT_BYTES)
    const loaded = await s.load()
    expect(loaded).not.toBeNull()
    const ids = loaded?.queue.map((c) => c.id) ?? []
    expect(ids.length).toBeGreaterThan(0)
    expect(ids.length).toBeLessThan(60)
    expect(ids).toContain('c59') // самая новая осталась
    expect(ids).not.toContain('c0') // самая старая выпала
  })

  it('oversize trimming compares instants, not strings (mixed offsets)', async () => {
    const b = fakeBridge()
    const s = createStore(b)
    const queue = Array.from({ length: 60 }, (_, i) => card(i, '😀'))
    // c0: 05:00Z, но строкой «10:00…» больше всех «08:…Z» — старая карточка не должна пережить новые.
    queue[0] = { ...card(0, '😀'), created_at: '2026-11-25T10:00:00+05:00' }
    queue.forEach((c, i) => {
      if (i > 0) c.created_at = `2026-11-25T08:${String(i).padStart(2, '0')}:00Z`
    })
    await s.save(snap(queue))
    const ids = (await s.load())?.queue.map((c) => c.id) ?? []
    expect(ids).toContain('c59')
    expect(ids).not.toContain('c0')
  })

  it('token key is separate from snapshot', async () => {
    const b = fakeBridge()
    await createStore(b).saveToken('t')
    expect([...b.data.keys()]).toEqual([TOKEN_KEY])
  })
})

describe('onLifecycle', () => {
  it('maps foreground enter/exit and ignores others; unsubscribes', () => {
    let handler: (e: EvenHubEvent) => void = () => {}
    const unsub = vi.fn()
    const cb = vi.fn()
    const off = onLifecycle(
      {
        onEvenHubEvent: (h) => {
          handler = h
          return unsub
        },
      },
      cb,
    )
    const ev = (t: OsEventTypeList) => ({ sysEvent: { eventType: t } }) as EvenHubEvent
    handler(ev(OsEventTypeList.FOREGROUND_ENTER_EVENT))
    handler(ev(OsEventTypeList.FOREGROUND_EXIT_EVENT))
    handler(ev(OsEventTypeList.CLICK_EVENT))
    handler({} as EvenHubEvent)
    expect(cb.mock.calls).toEqual([[true], [false]])
    off()
    expect(unsub).toHaveBeenCalled()
  })
})
