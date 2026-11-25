import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import {
  Card,
  ClientEvent,
  DecideRequest,
  Item,
  PairConfirmRequest,
  PairStart,
  PairStatus,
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
    for (const opt of [...ServerEvent.options, ...ClientEvent.options]) {
      expect(types.has(opt.shape.type.value)).toBe(true)
    }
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
  it('rejects a wrong payload', () => {
    expect(
      WsEvent.safeParse({
        type: 'card.decide',
        payload: { card_id: 'x', decision: 'maybe', version: 1 },
      }).success,
    ).toBe(false)
  })
})
