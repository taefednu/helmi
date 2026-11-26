import { describe, expect, it } from 'vitest'
import { seedAgents, seedItems } from '../mocks/seed'
import type { AppEvent } from './events'
import { displayModeOf, initialState, promptChunks, reduce, type AppState } from './machine'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const home: AppState = {
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items: seedItems(NOW),
  agents: seedAgents(NOW),
}
const run = (from: AppState, events: AppEvent[]): AppState =>
  events.reduce((s, e) => reduce(s, e).state, from)
const g = (gesture: 'swipe_down' | 'swipe_up' | 'tap' | 'double_tap'): AppEvent => ({
  kind: 'gesture',
  gesture,
})

describe('F14 prompter gestures', () => {
  // «Питч» — последнее дело питчера (ранг done): два свайпа вниз, тап.
  const opened = () =>
    run(home, [
      { kind: 'open_agent', agentId: 'pitcher' },
      g('swipe_down'),
      g('swipe_down'),
      g('tap'),
    ])

  it('reads the mode from the tile, default cards', () => {
    expect(displayModeOf(opened())).toBe('prompter')
    expect(displayModeOf(run(home, [{ kind: 'open_agent', agentId: 'errands' }]))).toBe('cards')
  })

  it('swipe moves the chunk and stops at both ends', () => {
    const s0 = opened()
    expect(s0.screen).toBe('item')
    expect(s0.chunk).toBe(0)
    const n = promptChunks(s0).length
    const s1 = reduce(s0, g('swipe_down')).state
    expect(s1.chunk).toBe(1)
    expect(reduce(s1, g('swipe_up')).state.chunk).toBe(0)
    expect(reduce(s0, g('swipe_up')).state.chunk).toBe(0)
    const end = run(
      s0,
      Array.from({ length: n + 3 }, () => g('swipe_down')),
    )
    expect(end.chunk).toBe(n - 1)
  })

  it('double tap goes back to the list; reopening starts at chunk 0', () => {
    const s1 = reduce(opened(), g('swipe_down')).state
    const back = reduce(s1, g('double_tap')).state
    expect(back.screen).toBe('agent')
    const again = reduce({ ...back, itemIndex: 2 }, g('tap')).state
    expect(again.screen).toBe('item')
    expect(again.chunk).toBe(0)
  })

  it('swipe on a cards item does not touch the chunk', () => {
    const s = run(home, [{ kind: 'open_agent', agentId: 'errands' }, g('tap'), g('swipe_down')])
    expect(s.screen).toBe('item')
    expect(s.chunk).toBe(0)
  })
})
