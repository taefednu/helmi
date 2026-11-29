import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NET } from '../config'
import { seed } from '../mocks/seed'
import { TUNNEL_HEADERS, createLiveApi, type LiveTokenStore, type WsLike } from './live'
import type { ServerEvent } from './types'

class FakeWs implements WsLike {
  static all: FakeWs[] = []
  readyState = 1
  sent: (string | Uint8Array)[] = []
  closed = false
  onmessage: ((ev: { data: unknown }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  constructor(readonly url: string) {
    FakeWs.all.push(this)
  }
  send(d: string | Uint8Array): void {
    this.sent.push(d)
  }
  close(): void {
    this.closed = true
  }
  push(e: unknown): void {
    this.onmessage?.({ data: JSON.stringify(e) })
  }
  /** Все отправленные JSON-сообщения (без бинарных кадров). */
  all(): { type: string; payload: Record<string, unknown> }[] {
    return this.sent.filter((x): x is string => typeof x === 'string').map((x) => JSON.parse(x))
  }
  /** То же без client.state (его после каждого hello шлёт клиент; проверяет отдельный тест). */
  json(): { type: string; payload: Record<string, unknown> }[] {
    return this.all().filter((e) => e.type !== 'client.state')
  }
}

const s = seed()
const hello = {
  type: 'hello',
  payload: { status: s.status, queue: s.queue, recent: [], now: '2026-11-25T05:00:00Z' },
}
const flush = async (): Promise<void> => void (await vi.advanceTimersByTimeAsync(0))

function setup(
  opts: { token?: string | null; mode?: 'live' | 'replay'; fetch?: typeof fetch } = {},
) {
  let stored: string | null = opts.token === undefined ? 'tok' : opts.token
  const tokens: LiveTokenStore = {
    loadToken: () => Promise.resolve(stored),
    saveToken: (t) => Promise.resolve(void (stored = t)),
    clearToken: () => Promise.resolve(void (stored = null)),
  }
  const events: ServerEvent[] = []
  const conn: boolean[] = []
  const pairs: { code: string | null; url: string }[] = []
  const fetchFn = vi.fn(opts.fetch ?? (() => Promise.resolve(new Response('{}', { status: 200 }))))
  const api = createLiveApi({
    mode: opts.mode ?? 'live',
    apiUrl: 'http://api.test',
    wsUrl: 'ws://api.test/ws',
    tokens,
    createSocket: (url) => new FakeWs(url),
    fetch: (u, i) => fetchFn(u, i),
  })
  const stop = api.connect(
    (e) => events.push(e),
    (up) => conn.push(up),
    (p) => pairs.push(p),
  )
  return { api, stop, events, conn, pairs, fetchFn, stored: () => stored }
}
const last = (): FakeWs => {
  const w = FakeWs.all.at(-1)
  if (!w) throw new Error('no socket')
  return w
}

beforeEach(() => {
  vi.useFakeTimers()
  FakeWs.all = []
  vi.spyOn(console, 'warn').mockImplementation(() => undefined)
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('connection', () => {
  it('opens ws with token and is up only after hello', async () => {
    const t = setup()
    await flush()
    expect(last().url).toBe('ws://api.test/ws?token=tok')
    expect(t.conn).toEqual([])
    last().push(hello)
    expect(t.conn).toEqual([true])
    expect(t.events[0]?.type).toBe('hello')
    t.stop()
  })

  it('skips invalid messages and anything before hello', async () => {
    const t = setup()
    await flush()
    last().onmessage?.({ data: 'not json' })
    last().push({ type: 'card.new', payload: { nope: 1 } })
    last().push({ type: 'status', payload: s.status })
    expect(t.events).toEqual([])
    expect(console.warn).toHaveBeenCalledWith('[nod]', 'invalid server message skipped')
    t.stop()
  })

  it('reconnects with backoff after close and reports down once', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    last().onclose?.()
    last().onerror?.() // дубль от того же сокета игнорируется
    expect(t.conn).toEqual([true, false])
    expect(FakeWs.all).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    expect(FakeWs.all).toHaveLength(2)
    last().onclose?.() // не дошёл до hello → задержка растёт
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    expect(FakeWs.all).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    expect(FakeWs.all).toHaveLength(3)
    last().push(hello)
    expect(t.conn.at(-1)).toBe(true)
    t.stop()
  })

  it('pings every 15 s while up', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    await vi.advanceTimersByTimeAsync(NET.pingMs * 2)
    expect(
      last()
        .json()
        .filter((m) => m.type === 'ping'),
    ).toHaveLength(2)
    t.stop()
  })

  it('closes a silent socket after 2x pingMs and reconnects', async () => {
    const t = setup()
    await flush()
    const first = last()
    first.push(hello)
    await vi.advanceTimersByTimeAsync(NET.pingMs * 2)
    expect(first.closed).toBe(false)
    await vi.advanceTimersByTimeAsync(NET.pingMs)
    expect(first.closed).toBe(true)
    expect(t.conn.at(-1)).toBe(false)
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    expect(FakeWs.all).toHaveLength(2)
    t.stop()
  })

  it('any server message keeps the socket alive', async () => {
    const t = setup()
    await flush()
    const first = last()
    first.push(hello)
    for (let i = 0; i < 6; i++) {
      await vi.advanceTimersByTimeAsync(NET.pingMs)
      first.push({ type: 'pong', payload: {} })
    }
    expect(first.closed).toBe(false)
    expect(FakeWs.all).toHaveLength(1)
    t.stop()
  })

  it('probe pings at once, drops a silent socket, skips the reconnect wait', async () => {
    const t = setup()
    await flush()
    const first = last()
    first.push(hello)
    t.api.probe?.()
    expect(first.json().filter((m) => m.type === 'ping')).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(NET.pingMs * 2 + 1)
    t.api.probe?.()
    expect(first.closed).toBe(true)
    expect(FakeWs.all).toHaveLength(1)
    t.api.probe?.() // ждём переподключения → открыть сейчас
    expect(FakeWs.all).toHaveLength(2)
    t.stop()
  })

  it('replay: no token, no pairing', async () => {
    const t = setup({ mode: 'replay', token: null })
    await flush()
    expect(last().url).toBe('ws://api.test/ws')
    expect(t.pairs).toEqual([])
    t.stop()
  })
})

describe('decisions', () => {
  it('offline decision is sent once after next hello', async () => {
    const t = setup()
    await flush()
    await t.api.decide('c1', 'approve', 3) // связи ещё нет
    expect(last().json()).toEqual([])
    last().push(hello)
    expect(last().json()).toEqual([
      { type: 'card.decide', payload: { card_id: 'c1', decision: 'approve', version: 3 } },
    ])
    last().onclose?.()
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    last().push(hello)
    expect(last().json()).toEqual([]) // повторно не уходит
    t.stop()
  })

  it('look sends card.look with the version', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    await t.api.look('c1', 4)
    expect(last().json()).toEqual([{ type: 'card.look', payload: { card_id: 'c1', version: 4 } }])
    t.stop()
  })

  it('split sends card.decide split with the version', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    await t.api.split('c1', 4)
    expect(last().json()).toEqual([
      { type: 'card.decide', payload: { card_id: 'c1', decision: 'split', version: 4 } },
    ])
    t.stop()
  })

  it('stale_card is passed to the machine and the decision is not retried', async () => {
    const t = setup()
    await flush()
    await t.api.decide('c1', 'approve', 1)
    last().push(hello)
    last().push({ type: 'error', payload: { code: 'stale_card', message: 'stale' } })
    last().push({ type: 'card.update', payload: { ...s.queue[0], version: 2 } })
    expect(t.events.map((e) => e.type)).toEqual(['hello', 'error', 'card.update'])
    last().onclose?.()
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    last().push(hello)
    expect(
      last()
        .json()
        .filter((m) => m.type === 'card.decide'),
    ).toEqual([])
    t.stop()
  })
})

describe('CP2: client.state, retry, receipts', () => {
  it('F6 client.state: foreground=true after every hello, changes are sent, offline change goes with the next hello', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    expect(last().all()).toEqual([{ type: 'client.state', payload: { foreground: true } }])
    t.api.clientState(false)
    t.api.clientState(true)
    expect(last().all().slice(1)).toEqual([
      { type: 'client.state', payload: { foreground: false } },
      { type: 'client.state', payload: { foreground: true } },
    ])
    t.api.clientState(false)
    last().onclose?.()
    t.api.clientState(true) // связи нет: уйдёт после hello
    await vi.advanceTimersByTimeAsync(NET.reconnectBaseMs)
    expect(last().all()).toEqual([])
    last().push(hello)
    expect(last().all()).toEqual([{ type: 'client.state', payload: { foreground: true } }])
    t.stop()
  })

  it('itemAct sends item.act; offline rejects', async () => {
    const t = setup()
    await flush()
    await expect(t.api.itemAct('i1')).rejects.toThrow()
    last().push(hello)
    await t.api.itemAct('i1')
    expect(last().json().at(-1)).toEqual({ type: 'item.act', payload: { item_id: 'i1' } })
    t.stop()
  })

  it('itemDismiss sends item.dismiss; offline rejects', async () => {
    const t = setup()
    await flush()
    await expect(t.api.itemDismiss('i1')).rejects.toThrow()
    last().push(hello)
    await t.api.itemDismiss('i1')
    expect(last().json().at(-1)).toEqual({ type: 'item.dismiss', payload: { item_id: 'i1' } })
    t.stop()
  })

  it('retry is a card.decide with the version', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    await t.api.decide('c1', 'retry', 5)
    expect(last().json().at(-1)).toEqual({
      type: 'card.decide',
      payload: { card_id: 'c1', decision: 'retry', version: 5 },
    })
    t.stop()
  })

  it('agents and item.upsert reach the machine, hello keeps agents and items', async () => {
    const t = setup()
    await flush()
    const tile = {
      id: 'inbox',
      name: 'Входящие',
      icon_key: 'inbox',
      line: 'Всё спокойно',
      needs_you: 0,
    }
    last().push({ ...hello, payload: { ...hello.payload, agents: [tile], items: [] } })
    last().push({ type: 'agents', payload: { agents: [tile] } })
    expect(t.events.map((e) => e.type)).toEqual(['hello', 'agents'])
    expect(t.events[0]).toMatchObject({ payload: { agents: [tile], items: [] } })
    t.stop()
  })

  it('receipt: GET /api/receipts/{id} with Bearer; 404 rejects', async () => {
    const r = {
      id: 'r1',
      card_id: 'c1',
      kind: 'tg.message',
      target: 'Sam',
      at: '2026-11-28T10:01:00+05:00',
      text: 'Привет',
      ref: '1',
    }
    const t = setup({
      fetch: (u) =>
        Promise.resolve(
          String(u).endsWith('/r1')
            ? Response.json(r)
            : Response.json({ code: 'unknown_receipt' }, { status: 404 }),
        ),
    })
    await flush()
    expect(await t.api.receipt('r1')).toEqual(r)
    expect(t.fetchFn).toHaveBeenCalledWith('http://api.test/api/receipts/r1', {
      headers: { ...TUNNEL_HEADERS, Authorization: 'Bearer tok' },
    })
    await expect(t.api.receipt('nope')).rejects.toThrow()
    t.stop()
  })
})

describe('audio', () => {
  it('start, frames, end / cancel', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    t.api.audioStart('edit', 'c1')
    t.api.audioFrame(new Uint8Array([1, 2]))
    t.api.audioEnd()
    t.api.audioFrame(new Uint8Array([3])) // после end кадры не шлём
    t.api.audioStart('command')
    t.api.audioCancel()
    const w = last()
    expect(
      w.sent.map((x) => (typeof x === 'string' ? (JSON.parse(x) as { type: string }).type : 'pcm')),
    ).toEqual(['client.state', 'audio.start', 'pcm', 'audio.end', 'audio.start', 'audio.cancel'])
    expect(w.json()[0]?.payload).toEqual({ purpose: 'edit', card_id: 'c1', sample_rate: 16000 })
    t.stop()
  })
})

describe('CP4 agents by voice', () => {
  it('audio.start carries the screen context; tap on S11 sends agent.create with the draft id', async () => {
    const t = setup()
    await flush()
    last().push(hello)
    t.api.audioStart('command', undefined, undefined, 'home')
    t.api.audioStart('command', undefined, undefined, 'clients')
    await t.api.agentCreate('d1')
    const sent = last().json()
    expect(sent.map((x) => x.payload)).toEqual(
      expect.arrayContaining([
        { purpose: 'command', context: 'home', sample_rate: 16000 },
        { purpose: 'command', context: 'clients', sample_rate: 16000 },
        { draft_id: 'd1' },
      ]),
    )
    expect(sent.at(-1)?.type).toBe('agent.create')
    t.stop()
  })
})

describe('REST and 401', () => {
  it('fetchQueue sends Bearer', async () => {
    const t = setup({ fetch: () => Promise.resolve(Response.json(s.queue)) })
    await flush()
    expect(await t.api.fetchQueue()).toHaveLength(s.queue.length)
    expect(t.fetchFn).toHaveBeenCalledWith('http://api.test/api/queue', {
      headers: { ...TUNNEL_HEADERS, Authorization: 'Bearer tok' },
    })
    t.stop()
  })

  it('401 erases the token and starts pairing', async () => {
    const t = setup({
      fetch: (u) =>
        Promise.resolve(
          String(u).endsWith('/api/queue')
            ? new Response('', { status: 401 })
            : Response.json({ pair_id: 'p1', code: '123456' }),
        ),
    })
    await flush()
    last().push(hello)
    await expect(t.api.fetchQueue()).rejects.toThrow('unauthorized')
    await flush()
    expect(t.stored()).toBeNull()
    expect(last().closed).toBe(true)
    expect(t.pairs.at(-1)).toEqual({ code: '123456', url: 'http://api.test/pair' })
    t.stop()
  })

  it('tokenInvalid() (phone pages answered 401) erases the token and starts pairing', async () => {
    const t = setup({
      fetch: () => Promise.resolve(Response.json({ pair_id: 'p1', code: '123456' })),
    })
    await flush()
    last().push(hello)
    t.api.tokenInvalid?.()
    await flush()
    expect(t.stored()).toBeNull()
    expect(t.pairs.at(-1)).toEqual({ code: '123456', url: 'http://api.test/pair' })
    t.stop()
  })

  it('ws closed before hello + 401 on /api/status → pairing', async () => {
    const t = setup({ fetch: () => Promise.resolve(new Response('', { status: 401 })) })
    await flush()
    last().onclose?.()
    await flush()
    expect(t.stored()).toBeNull()
    expect(t.pairs[0]).toEqual({ code: null, url: 'http://api.test/pair' })
    t.stop()
  })
})

describe('pairing', () => {
  it('no token: start, poll waiting then paired, token saved, ws opened with it', async () => {
    let polls = 0
    const t = setup({
      token: null,
      fetch: (u) => {
        const url = String(u)
        if (url.endsWith('/api/pair/start'))
          return Promise.resolve(Response.json({ pair_id: 'p1', code: '482915' }))
        polls++
        return Promise.resolve(
          Response.json(polls < 2 ? { status: 'waiting' } : { status: 'paired', token: 'new' }),
        )
      },
    })
    await flush()
    expect(t.pairs.at(-1)).toEqual({ code: '482915', url: 'http://api.test/pair' })
    expect(FakeWs.all).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(NET.pairPollMs)
    expect(FakeWs.all).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(NET.pairPollMs)
    expect(t.stored()).toBe('new')
    expect(last().url).toBe('ws://api.test/ws?token=new')
    t.stop()
  })

  it('expired code (poll 404) requests a new one', async () => {
    let starts = 0
    const t = setup({
      token: null,
      fetch: (u) => {
        if (String(u).endsWith('/api/pair/start')) {
          starts++
          return Promise.resolve(Response.json({ pair_id: `p${starts}`, code: `00000${starts}` }))
        }
        return Promise.resolve(new Response('', { status: 404 }))
      },
    })
    await flush()
    await vi.advanceTimersByTimeAsync(NET.pairPollMs)
    expect(starts).toBe(2)
    expect(t.pairs.at(-1)?.code).toBe('000002')
    t.stop()
  })

  it('builtAvatar: GET built.png with the pairing token, returns base64; failure or 404 → null', async () => {
    const png = new Uint8Array([137, 80, 78, 71, 1, 2, 3])
    const t = setup({
      fetch: (u) =>
        Promise.resolve(
          String(u).includes('size=128')
            ? new Response(png, { status: 200 })
            : new Response('', { status: 404 }),
        ),
    })
    await flush()
    const parts = { head: 'round', top: 'cap' }
    expect(await t.api.builtAvatar?.(parts, 128, 'bright')).toBe(btoa(String.fromCharCode(...png)))
    const [url, init] = t.fetchFn.mock.calls.at(-1) ?? []
    const u = new URL(String(url))
    expect(u.pathname).toBe('/api/characters/built.png')
    expect(JSON.parse(u.searchParams.get('parts') ?? '')).toEqual(parts)
    expect([u.searchParams.get('size'), u.searchParams.get('brightness')]).toEqual([
      '128',
      'bright',
    ])
    expect(init).toEqual({ headers: { ...TUNNEL_HEADERS, Authorization: 'Bearer tok' } })
    expect(await t.api.builtAvatar?.(parts, 64, 'dim')).toBeNull()
    t.stop()
  })
})
