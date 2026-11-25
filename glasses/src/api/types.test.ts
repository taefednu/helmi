import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { Card, ClientEvent, ServerEvent, Status, WsEvent } from './types'

const fixture = (name: string): unknown =>
  JSON.parse(
    readFileSync(new URL(`../../../docs/product/fixtures/${name}`, import.meta.url), 'utf8'),
  )

describe('contract fixtures', () => {
  it('card.json is a Card', () => {
    expect(() => Card.parse(fixture('card.json'))).not.toThrow()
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
      types.add(e.type)
    }
    for (const opt of [...ServerEvent.options, ...ClientEvent.options]) {
      expect(types.has(opt.shape.type.value)).toBe(true)
    }
  })
  it('rejects a wrong payload', () => {
    expect(
      WsEvent.safeParse({ type: 'card.decide', payload: { card_id: 'x', decision: 'maybe' } })
        .success,
    ).toBe(false)
  })
})
