import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { edgeCases, seed, seedAgentCards, seedAgentDraft, seedEditToast } from '../mocks/seed'
import { TIMERS } from '../config'
import { createMockApi } from './mock'
import { Card, ServerEvent } from './types'

const types = (evs: ServerEvent[]) => evs.map((e) => e.type)

function setup(opts: Parameters<typeof createMockApi>[0] = {}) {
  const api = createMockApi(opts)
  const events: ServerEvent[] = []
  const conn: boolean[] = []
  const off = api.connect(
    (e) => events.push(e),
    (u) => conn.push(u),
  )
  return { api, events, conn, off }
}

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

describe('mock api', () => {
  it('hello first, then scripted timeline; every event parses', async () => {
    const { events, conn } = setup()
    expect(conn).toEqual([true])
    expect(types(events)).toEqual(['hello'])
    await vi.advanceTimersByTimeAsync(10_000)
    expect(types(events)).toEqual([
      'hello',
      'card.thinking',
      'agent.step',
      'agent.step',
      'agent.step',
      'card.new',
      'status',
    ])
    for (const e of events) expect(() => ServerEvent.parse(e)).not.toThrow()
    const last = events.at(-1)
    expect(last?.type === 'status' && last.payload.waiting).toBe(seed().queue.length + 1)
  })

  it('nothing before introMs', async () => {
    const { events } = setup()
    await vi.advanceTimersByTimeAsync(2_900)
    expect(types(events)).toEqual(['hello'])
  })

  it('unsubscribe cancels pending timers', async () => {
    const { events, off } = setup()
    off()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(types(events)).toEqual(['hello'])
    expect(vi.getTimerCount()).toBe(0)
  })

  it('approve -> card.done + status; second decide is a no-op', async () => {
    const { api, events } = setup({ queue: edgeCases.manyCards(3), introMs: 60_000 }) // без сценарной карточки
    const id = events[0]?.type === 'hello' ? (events[0].payload.queue[0]?.id ?? '') : ''
    await api.decide(id, 'approve', 1)
    await api.decide(id, 'approve', 1)
    await api.decide(id, 'skip', 1)
    await vi.advanceTimersByTimeAsync(TIMERS.mockUndoMs + 1_000)
    const done = events.filter((e) => e.type === 'card.done')
    expect(done).toHaveLength(1)
    const st = events.filter((e) => e.type === 'status').at(-1)
    expect(st?.type === 'status' && [st.payload.waiting, st.payload.done_today]).toEqual([2, 1])
    const d = done[0]
    expect(d?.type === 'card.done' && d.payload.summary.length).toBeLessThanOrEqual(3)
    expect((await api.fetchQueue()).map((c) => c.id)).not.toContain(id)
  })

  it('approve opens the undo window; no card.done until it is over', async () => {
    const { api, events } = setup({ queue: edgeCases.manyCards(2) })
    const id = edgeCases.manyCards(2)[0]?.id ?? ''
    await api.decide(id, 'approve', 1)
    const upd = events.filter((e) => e.type === 'card.update').at(-1)
    expect(upd?.type === 'card.update' && [upd.payload.status, upd.payload.undo_ms]).toEqual([
      'approved',
      TIMERS.mockUndoMs,
    ])
    await vi.advanceTimersByTimeAsync(TIMERS.mockUndoMs - 1)
    expect(types(events)).not.toContain('card.done')
  })

  it('undo in the window: pending again (version+1), nothing is ever done', async () => {
    const { api, events } = setup({ queue: edgeCases.manyCards(2) })
    const id = edgeCases.manyCards(2)[0]?.id ?? ''
    await api.decide(id, 'approve', 1)
    await vi.advanceTimersByTimeAsync(2_000)
    await api.decide(id, 'undo', 1)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(types(events)).not.toContain('card.done')
    const upd = events.filter((e) => e.type === 'card.update').at(-1)
    expect(upd?.type === 'card.update' && [upd.payload.status, upd.payload.version]).toEqual([
      'pending',
      2,
    ])
    expect((await api.fetchQueue()).map((c) => c.id)).toContain(id)
    await api.decide(id, 'undo', 2) // already pending: no-op
  })

  it('undo after the window is a no-op', async () => {
    const { api, events } = setup({ queue: edgeCases.manyCards(2) })
    const id = edgeCases.manyCards(2)[0]?.id ?? ''
    await api.decide(id, 'approve', 1)
    await vi.advanceTimersByTimeAsync(TIMERS.mockUndoMs + 1_000)
    await api.decide(id, 'undo', 1)
    expect(types(events)).toContain('card.done')
    expect(events.filter((e) => e.type === 'card.update').at(-1)).toMatchObject({
      payload: { status: 'executing' },
    })
  })

  it('done summary is grapheme-safe: no lone surrogates for emoji / long names', async () => {
    const base = edgeCases.manyCards(1)[0]
    if (!base) throw new Error('seed')
    const tg = { kind: 'tg.send_message' as const, chat_id: '1', text: 't' }
    const card: Card = {
      ...base,
      actions: [
        { ...tg, chat_title: `${'a'.repeat(23)}😀😀😀` },
        { ...tg, chat_title: '😀'.repeat(40) },
        { kind: 'reminder.create', text: `${'b'.repeat(31)}😀😀`, at: '2026-11-26T09:00:00Z' },
      ],
    }
    const { api, events } = setup({ queue: [card] })
    await api.decide(card.id, 'approve', 1)
    await vi.advanceTimersByTimeAsync(TIMERS.mockUndoMs + 1_000)
    const d = events.find((e) => e.type === 'card.done')
    const summary = d?.type === 'card.done' ? d.payload.summary : []
    expect(summary).toHaveLength(3)
    for (const line of summary) {
      expect(line).not.toMatch(
        /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/,
      )
      expect([...new Intl.Segmenter().segment(line)].length).toBeLessThanOrEqual(32)
    }
  })

  it('skip removes card and updates status', async () => {
    const { api, events } = setup({ queue: edgeCases.manyCards(2) })
    await api.decide(edgeCases.manyCards(2)[0]?.id ?? '', 'skip', 1)
    const st = events.at(-1)
    expect(st?.type === 'status' && [st.payload.waiting, st.payload.done_today]).toEqual([1, 0])
    expect(await api.fetchQueue()).toHaveLength(1)
  })

  it('fetchQueue returns positioned cards; empty queue works', async () => {
    const q = await setup().api.fetchQueue()
    expect(q).toHaveLength(seed().queue.length + seedAgentCards().length) // + черновики Поручений и Клиентов
    expect(q[1]).toMatchObject({ queue_pos: 2, queue_total: q.length })
    for (const c of q) expect(() => Card.parse(c)).not.toThrow()
    expect(await setup({ queue: edgeCases.emptyQueue }).api.fetchQueue()).toEqual([])
  })

  it('setAgent and clearQueue emit status', async () => {
    const { api, events } = setup()
    await api.setAgent('paused')
    const s1 = events.at(-1)
    expect(s1?.type === 'status' && s1.payload.agent).toBe('paused')
    await api.clearQueue()
    const s2 = events.at(-1)
    expect(s2?.type === 'status' && s2.payload.waiting).toBe(0)
    expect(await api.fetchQueue()).toEqual([])
  })

  it('voice command with zero frames still yields cards', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    events.length = 0
    api.audioStart('command')
    api.audioEnd()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(types(events).slice(0, 1)).toEqual(['card.thinking'])
    expect(events.filter((e) => e.type === 'card.new')).toHaveLength(2)
    for (const e of events) expect(() => ServerEvent.parse(e)).not.toThrow()
  })

  it('voice edit updates the given card', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    const id = seed().queue[0]?.id ?? ''
    events.length = 0
    api.audioStart('edit', id)
    api.audioFrame(new Uint8Array(4))
    api.audioEnd()
    await vi.advanceTimersByTimeAsync(5_000)
    const u = events.find((e) => e.type === 'card.update')
    expect(u?.type === 'card.update' && u.payload.id).toBe(id)
    expect(types(events)).not.toContain('card.new')
  })

  it('voice inside an agent: steps, then item.upsert of that item', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    events.length = 0
    api.audioStart('agent', undefined, { agentId: 'errands', itemId: 'seed-item-errands-alina' })
    api.audioEnd()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(types(events)).toEqual(['agent.step', 'item.upsert'])
    for (const e of events) expect(() => ServerEvent.parse(e)).not.toThrow()
  })

  it('voice on home: any phrase gives the same draft; create adds the tile after agent.created', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    events.length = 0
    api.audioStart('command', undefined, undefined, 'home')
    api.audioEnd()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(types(events)).toEqual(['agent.draft'])
    const d = events[0]
    expect(d?.type === 'agent.draft' && d.payload.draft_id).toBe(seedAgentDraft().draft_id)
    events.length = 0
    await api.agentCreate(seedAgentDraft().draft_id)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(types(events)).toEqual(['agent.created', 'agents'])
    for (const e of events) expect(() => ServerEvent.parse(e)).not.toThrow()
    events.length = 0
    await api.agentCreate('nope')
    expect(types(events)).toEqual(['error'])
  })

  it('voice inside an agent: agent.edited with the backend phrase; unknown agent is an error', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    events.length = 0
    api.audioStart('command', undefined, undefined, 'clients')
    api.audioEnd()
    await vi.advanceTimersByTimeAsync(5_000)
    const e = events[0]
    expect(e?.type === 'agent.edited' && [e.payload.agent_id, e.payload.toast]).toEqual([
      'clients',
      seedEditToast(),
    ])
    events.length = 0
    api.audioStart('command', undefined, undefined, 'ghost')
    api.audioEnd()
    expect(events[0]?.type === 'error' && events[0].payload.code).toBe('unknown_agent')
  })

  it('look: thinking (version+1), then the redrawn card (version+2); no photo -> error', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    const c = seed().queue.find((x) => x.has_photo)
    expect(c).toBeDefined()
    events.length = 0
    await api.look(c?.id ?? '', c?.version ?? 0)
    await vi.advanceTimersByTimeAsync(5_000)
    const ups = events.filter((e) => e.type === 'card.update').map((e) => e.payload as Card)
    expect(ups.map((u) => [u.status, u.version])).toEqual([
      ['thinking', 2],
      ['pending', 3],
    ])
    expect(ups[1]?.preview).toBe(seed().lookedReply)
    events.length = 0
    await api.look(seed().queue[0]?.id === c?.id ? 'x' : (seed().queue[0]?.id ?? ''), 1)
    expect(events.map((e) => e.type)).toEqual(['error'])
  })

  it('split: the card is skipped (version+1), one new card per message; otherwise an error', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    const c = seed().queue.find((x) => (x.parts ?? 1) >= 2)
    expect(c?.parts).toBe(3)
    events.length = 0
    await api.split(c?.id ?? '', 99)
    expect(events.map((e) => e.type)).toEqual(['error', 'card.update'])
    events.length = 0
    await api.split(c?.id ?? '', c?.version ?? 0)
    await vi.advanceTimersByTimeAsync(5_000)
    const ups = events.filter((e) => e.type === 'card.update').map((e) => e.payload as Card)
    expect(ups.map((u) => [u.id, u.status, u.version])).toEqual([[c?.id, 'skipped', 2]])
    const news = events.filter((e) => e.type === 'card.new').map((e) => e.payload as Card)
    expect(news).toHaveLength(3)
    expect(news.every((n) => n.status === 'pending' && n.parts === undefined)).toBe(true)
    events.length = 0
    await api.split(seed().queue[0]?.id ?? '', 1) // a card without parts
    expect(events.map((e) => e.type)).toEqual(['error'])
  })

  it('audioCancel emits nothing', async () => {
    const { api, events } = setup({ introMs: 1e9 })
    events.length = 0
    api.audioStart('command')
    api.audioCancel()
    api.audioEnd()
    await vi.advanceTimersByTimeAsync(5_000)
    expect(events).toEqual([])
  })

  it('setOnline drops events and resyncs with hello', async () => {
    const { api, events, conn } = setup()
    api.setOnline(false)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(types(events)).toEqual(['hello'])
    api.setOnline(true)
    expect(conn).toEqual([true, false, true])
    const h = events.at(-1)
    expect(h?.type === 'hello' && h.payload.queue.length).toBe(
      seed().queue.length + seedAgentCards().length + 1,
    )
  })

  it('uses an injected scheduler', () => {
    const calls: number[] = []
    setup({ scheduler: { after: (_f, ms) => (calls.push(ms), () => undefined) } })
    expect(calls[0]).toBe(3000)
  })
})
