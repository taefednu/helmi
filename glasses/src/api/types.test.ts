import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { seedAgentDraft } from '../mocks/seed'
import {
  AgentTile,
  Card,
  ClientEvent,
  DecideRequest,
  Item,
  PairConfirmRequest,
  PairStart,
  PairStatus,
  Receipt,
  ServerEvent,
  Status,
  WsEvent,
} from './types'

const fixture = (name: string): unknown =>
  JSON.parse(
    readFileSync(new URL(`../../../docs/product/fixtures/${name}`, import.meta.url), 'utf8'),
  )

describe('contract fixtures', () => {
  it('card.json is a Card', () => {
    expect(Card.parse(fixture('card.json'))).toEqual(fixture('card.json'))
  })
  it('card.json carries parts, and a split decision validates', () => {
    expect(Card.parse(fixture('card.json')).parts).toBe(3)
    const events = fixture('ws-events.json') as { type: string; payload: { decision?: string } }[]
    const split = events.find((e) => e.payload.decision === 'split')
    expect(ClientEvent.parse(split)).toEqual(split)
  })
  it('card-thinking.json is a thinking Card with empty text and no actions', () => {
    const c = Card.parse(fixture('card-thinking.json'))
    expect(c).toMatchObject({ status: 'thinking', gist: '', actions: [] })
  })
  it('card-catch-up.json is a catch_up Card without actions', () => {
    const c = Card.parse(fixture('card-catch-up.json'))
    expect(c).toMatchObject({ source: 'catch_up', status: 'pending', actions: [] })
  })
  it('rest.json bodies validate', () => {
    const r = fixture('rest.json') as Record<string, unknown>
    PairStart.parse(r['pair_start'])
    PairConfirmRequest.parse(r['pair_confirm_request'])
    expect(PairStatus.parse(r['pair_waiting']).status).toBe('waiting')
    expect(PairStatus.parse(r['pair_paired']).status).toBe('paired')
    DecideRequest.parse(r['decide_request'])
    Card.parse(r['stale_response'])
  })
  it('item.json is a list of Items, round trip', () => {
    const items = fixture('item.json') as unknown[]
    expect(items.length).toBeGreaterThanOrEqual(3)
    for (const i of items) expect(Item.parse(i)).toEqual(i)
  })
  it('Item rejects an unknown state and a title over 46', () => {
    const ok = (fixture('item.json') as Record<string, unknown>[])[0]
    expect(() => Item.parse({ ...ok, state: 'sleeping' })).toThrow()
    expect(() => Item.parse({ ...ok, title: 'x'.repeat(47) })).toThrow()
  })
  it('status.json is a Status', () => {
    expect(() => Status.parse(fixture('status.json'))).not.toThrow()
  })
  it('every ws event validates against the schema of its own type', () => {
    const events = fixture('ws-events.json') as { type: string }[]
    const types = new Set<string>()
    for (const e of events) {
      const parsed = WsEvent.parse(e)
      expect(parsed.type).toBe(e.type)
      expect(parsed).toEqual(e) // zod молча срезает лишние поля: round-trip ловит поле, которого нет в схеме
      types.add(e.type)
    }
    // CP2: события без записи в ws-events.json проверяет тест ниже (по фикстурам плиток и дел)
    const cp2 = [
      'agents',
      'item.upsert',
      'client.state',
      'item.act',
      'item.dismiss',
      'agent.draft',
      'agent.created',
      'agent.edited',
      'agent.create',
      // v3 B1 (F25/F27): нет в общих фикстурах, пока бэкенд их не пишет
      'privacy.changed',
      'chat.stop_reading',
      // v3 F23: тост передачи; проверяется в state/machine.handoff.test.ts
      'agent.handoff',
    ]
    for (const opt of [...ServerEvent.options, ...ClientEvent.options]) {
      const t = opt.shape.type.value
      expect(types.has(t) || cp2.includes(t)).toBe(true)
    }
  })
  it('CP4 events validate: agent.draft, agent.created, agent.edited, agent.create, audio.start context', () => {
    const events = [
      { type: 'agent.draft', payload: seedAgentDraft() },
      { type: 'agent.created', payload: { agent_id: 'a1' } },
      { type: 'agent.edited', payload: { agent_id: 'a1', history_id: 'h1', toast: 'Be dry' } },
      { type: 'agent.create', payload: { draft_id: 'd1' } },
      {
        type: 'audio.start',
        payload: { purpose: 'command', context: 'home', sample_rate: 16000 },
      },
    ]
    for (const e of events) expect(WsEvent.parse(e)).toEqual(e)
    expect(() =>
      ServerEvent.parse({
        type: 'agent.edited',
        payload: { agent_id: 'a', history_id: 'h', toast: 'x'.repeat(47) },
      }),
    ).toThrow()
  })
  it('agent-tiles.json is a list of AgentTile, round trip; receipt.json is a Receipt', () => {
    const tiles = fixture('agent-tiles.json') as unknown[]
    expect(tiles.length).toBeGreaterThanOrEqual(3)
    for (const t of tiles) expect(AgentTile.parse(t)).toEqual(t)
    expect(Receipt.parse(fixture('receipt.json'))).toEqual(fixture('receipt.json'))
  })
  it('CP2 events validate: agents, item.upsert, client.state, hello with agents and items', () => {
    const tiles = fixture('agent-tiles.json') as unknown[]
    const items = fixture('item.json') as unknown[]
    const events = [
      { type: 'agents', payload: { agents: tiles } },
      { type: 'item.upsert', payload: items[0] },
      { type: 'client.state', payload: { foreground: false } },
      { type: 'item.act', payload: { item_id: 'i1' } },
      { type: 'card.done', payload: { card_id: 'c', summary: ['x'], receipt_id: 'r' } },
      { type: 'card.failed', payload: { card_id: 'c', error: 'Telegram is offline', retry: true } },
      { type: 'card.decide', payload: { card_id: 'c', decision: 'retry', version: 3 } },
    ]
    for (const e of events) expect(WsEvent.parse(e)).toEqual(e)
    const hello = {
      type: 'hello',
      payload: {
        status: Status.parse(fixture('status.json')),
        queue: [],
        recent: [],
        now: '2026-11-28T10:00:00+05:00',
        agents: tiles,
        items,
      },
    }
    expect(ServerEvent.parse(hello)).toEqual(hello)
  })
  it('AgentTile rejects an unknown icon_key and a name over 20; Card keeps agent_id', () => {
    const ok = (fixture('agent-tiles.json') as Record<string, unknown>[])[0]
    expect(() => AgentTile.parse({ ...ok, icon_key: 'rocket' })).toThrow()
    expect(() => AgentTile.parse({ ...ok, name: 'x'.repeat(21) })).toThrow()
    expect(Card.parse({ ...(fixture('card.json') as object), agent_id: 'errands' }).agent_id).toBe(
      'errands',
    )
  })
  it('rejects decide without version and unknown error code', () => {
    expect(
      WsEvent.safeParse({ type: 'card.decide', payload: { card_id: 'x', decision: 'skip' } })
        .success,
    ).toBe(false)
    expect(
      WsEvent.safeParse({ type: 'error', payload: { code: 'nope', message: '' } }).success,
    ).toBe(false)
  })
  it('card.failed.error allows 80 chars, not 81; unknown_item is an error code', () => {
    const f = (n: number) => ({
      type: 'card.failed',
      payload: { card_id: 'c', error: 'x'.repeat(n) },
    })
    expect(WsEvent.safeParse(f(80)).success).toBe(true)
    expect(WsEvent.safeParse(f(81)).success).toBe(false)
    expect(
      WsEvent.safeParse({ type: 'error', payload: { code: 'unknown_item', message: '' } }).success,
    ).toBe(true)
  })
  it('rejects a wrong payload', () => {
    expect(
      WsEvent.safeParse({
        type: 'card.decide',
        payload: { card_id: 'x', decision: 'maybe', version: 1 },
      }).success,
    ).toBe(false)
  })
})
