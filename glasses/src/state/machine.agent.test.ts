import { describe, expect, it } from 'vitest'
import type { Card, Item } from '../api/types'
import { seed, seedItems } from '../mocks/seed'
import type { AppEvent } from './events'
import { APPROVE_GUARD_MS } from '../config'
import { agentItems, currentItem, initialState, reduce, type AppState } from './machine'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const items = seedItems(NOW)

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
const tap = { kind: 'gesture', gesture: 'tap' } as const
const dbl = { kind: 'gesture', gesture: 'double_tap' } as const
const down = { kind: 'gesture', gesture: 'swipe_down' } as const
const up = { kind: 'gesture', gesture: 'swipe_up' } as const
const guard: AppEvent = { kind: 'tick', elapsedMs: APPROVE_GUARD_MS }
const open = (agentId: string): AppEvent[] => [
  { kind: 'items', items },
  { kind: 'open_agent', agentId },
]

describe('agent screens: transitions', () => {
  it('open_agent from IDLE shows S6 with the cursor on the first item', () => {
    const { s } = run(open('errands'))
    expect(s).toMatchObject({ screen: 'agent', agentId: 'errands', itemIndex: 0 })
  })

  it('items of the agent are ordered: needs_you, failed, waiting and working, done', () => {
    const state = (list: Item[]) =>
      run([
        { kind: 'items', items: list },
        { kind: 'open_agent', agentId: 'errands' },
      ]).s
    const mk = (id: string, st: Item['state']): Item => ({
      ...(items[0] as Item),
      id,
      state: st,
      agent_id: 'errands',
    })
    const s = state([mk('d', 'done'), mk('w', 'waiting'), mk('f', 'failed'), mk('n', 'needs_you')])
    expect(agentItems(s).map((i) => i.id)).toEqual(['n', 'f', 'w', 'd'])
  })

  it('swipe moves the cursor and clamps at both ends', () => {
    const { s } = run([...open('errands'), down, down, down, down])
    expect(s.itemIndex).toBe(2)
    expect(run([...open('errands'), up]).s.itemIndex).toBe(0)
  })

  it('tap opens S7 of the item under the cursor; double tap returns to S6, then IDLE', () => {
    const a = run([...open('errands'), down, tap])
    expect(a.s.screen).toBe('item')
    expect(currentItem(a.s)?.id).toBe('seed-item-errands-acts')
    const b = run([dbl], a.s)
    expect(b.s).toMatchObject({ screen: 'agent', itemIndex: 1 })
    expect(run([dbl], b.s).s.screen).toBe('idle')
  })

  it('double tap from S6 to IDLE does not let the next double tap shut the plugin down', () => {
    const { s, fx } = run([...open('errands'), dbl, dbl])
    expect(s.screen).toBe('idle')
    expect(fx).toEqual([])
  })

  it('tap on an empty S6 does nothing', () => {
    const { s } = run([
      { kind: 'items', items: [] },
      { kind: 'open_agent', agentId: 'errands' },
      tap,
    ])
    expect(s.screen).toBe('agent')
  })

  it.each(['needs_you', 'failed', 'working'] as const)(
    'no card on the server: tap on S7 (%s) emits no effects and never leaves S7',
    (state) => {
      const item = items.find((i) => i.state === state && i.agent_id !== 'none') as Item
      const base = run([
        { kind: 'items', items: [item] },
        { kind: 'open_agent', agentId: item.agent_id },
        tap,
      ])
      expect(base.s.screen).toBe('item')
      const after = run([guard, tap], base.s)
      // действия у дела нет: тап — первый пункт меню, «Сказать иначе» (голос), ничего не отправляется
      expect(
        (after.fx as { kind: string }[]).some((f) => f.kind === 'decide' || f.kind === 'item_act'),
      ).toBe(false)
      expect(['item', 'listening']).toContain(after.s.screen)
    },
  )

  it('tap on S7 with an action marks it as taken (demo notice), other items reset it', () => {
    const a = run([...open('errands'), tap, guard, tap])
    expect(a.s.acted).toBe(true)
    expect(run([dbl, down, tap], a.s).s.acted).toBe(false)
  })

  it('items arriving after the plugin is on S6 keep the screen', () => {
    const { s } = run([...open('errands'), { kind: 'items', items: [] }])
    expect(s).toMatchObject({ screen: 'agent', itemIndex: 0 })
  })

  it('open_agent is ignored away from IDLE (card in the way)', () => {
    const card = seed(NOW).queue[0] as Card
    const s0 = { ...initialState('idle'), queue: [card], cardId: card.id, screen: 'card' as const }
    expect(run(open('errands'), s0).s.screen).toBe('card')
  })

  it('connection loss from S7 returns to S7', () => {
    const a = run([...open('errands'), tap, { kind: 'connection', up: false }])
    expect(a.s.screen).toBe('offline')
    expect(run([{ kind: 'connection', up: true }], a.s).s.screen).toBe('item')
  })
})
