import { describe, expect, it } from 'vitest'
import type { Card, Item } from '../api/types'
import { TIMERS } from '../config'
import { seedAgentCards, seedItems } from '../mocks/seed'
import type { AppEvent } from './events'
import { currentItem, initialState, reduce, type AppState } from './machine'

const items = seedItems(new Date('2026-11-26T15:05:00+05:00'))
const run = (events: AppEvent[], from: AppState = initialState('idle')) => {
  let s = from
  const fx: unknown[] = []
  for (const e of events) {
    const r = reduce(s, e)
    s = r.state
    fx.push(...r.effects)
  }
  return { s, fx }
}
const g = (gesture: 'tap' | 'double_tap' | 'long_press' | 'long_release'): AppEvent => ({
  kind: 'gesture',
  gesture,
})
const open: AppEvent[] = [
  { kind: 'items', items },
  { kind: 'open_agent', agentId: 'errands' },
]
const upsert = (it: Item): AppEvent => ({
  kind: 'server',
  event: { type: 'item.upsert', payload: it },
})

describe('hold inside an agent (F18, F7-4)', () => {
  it('hold on S6 listens for the selected item with agent_id and item_id', () => {
    const { s, fx } = run([...open, g('long_press')])
    const it = currentItem(s)
    expect(it).toBeDefined()
    expect(s).toMatchObject({
      screen: 'listening',
      listening: { purpose: 'agent', returnTo: 'agent' },
    })
    expect(fx).toEqual([
      { kind: 'mic', on: true, purpose: 'agent', agentId: 'errands', itemId: it?.id },
    ])
  })

  it('hold on S7 uses the open item and returns to S7 on cancel', () => {
    const a = run([...open, g('tap')])
    const id = a.s.itemId
    const b = run([g('long_press')], a.s)
    expect(b.fx).toEqual([
      { kind: 'mic', on: true, purpose: 'agent', agentId: 'errands', itemId: id },
    ])
    expect(run([g('double_tap')], b.s).s).toMatchObject({ screen: 'item', itemId: id })
  })

  it('hold on an empty S6 does nothing (backend needs item_id)', () => {
    const { s, fx } = run([
      { kind: 'items', items: [] },
      { kind: 'open_agent', agentId: 'errands' },
      g('long_press'),
    ])
    expect(s.screen).toBe('agent')
    expect(fx).toEqual([])
  })

  it('release goes to THINKING for the item; the finished upsert returns to S7', () => {
    const a = run([...open, g('long_press'), g('long_release')])
    expect(a.s).toMatchObject({ screen: 'thinking', agentId: 'errands' })
    const it = currentItem({ ...a.s, screen: 'agent' }) as Item
    const working = run([upsert({ ...it, state: 'working' })], a.s).s
    expect(working.screen).toBe('thinking') // «в работе» ещё не результат
    const done = run([upsert({ ...it, state: 'needs_you' })], working).s
    expect(done).toMatchObject({ screen: 'item', itemId: it.id, actingItem: null })
  })

  it('a card.new during the wait does not pull us to the card screen', () => {
    const a = run([...open, g('long_press'), g('long_release')])
    const card = { ...(seedAgentCards()[0] as Card), id: 'fresh-card' }
    expect(
      run([{ kind: 'server', event: { type: 'card.new', payload: card } }], a.s).s.screen,
    ).toBe('thinking')
  })

  it('S9 gets the 45 s timeout like any wait', () => {
    const a = run([...open, g('long_press'), g('long_release')])
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.thinkingTimeoutMs }], a.s).s.screen).toBe(
      'failed',
    )
  })
})
