import { describe, expect, it } from 'vitest'
import type { Card, Item, ServerEvent } from '../api/types'
import { TIMERS } from '../config'
import { copy } from '../copy'
import { seedAgentCards, seedAgents, seedItems } from '../mocks/seed'
import { itemScreen } from '../ui/screens/item'
import { rememberedScreen } from '../ui/screens/remembered'
import type { AppEvent } from './events'
import { initialState, reduce, type AppState } from './machine'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const run = (events: AppEvent[], from: AppState = initialState('idle')) =>
  events.reduce((s, e) => reduce(s, e).state, from)
const srv = (event: ServerEvent): AppEvent => ({ kind: 'server', event })
const hello: AppEvent = srv({
  type: 'hello',
  payload: {
    status: {
      agent: 'live',
      mode: 'mock',
      waiting: 0,
      done_today: 0,
      incoming: 0,
      integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
    },
    queue: [],
    recent: [],
    now: NOW.toISOString(),
    agents: seedAgents(NOW),
    items: seedItems(NOW),
  },
})
const handoff = srv({
  type: 'agent.handoff',
  payload: {
    chain_id: 'c1',
    from: 'inbox',
    to: 'errands',
    item_id: 'seed-item-errands-alina',
    line: 'Inbox handed the task to Errands',
  },
})
const tap: AppEvent = { kind: 'gesture', gesture: 'tap' }
const inItem = [hello, { kind: 'open_agent', agentId: 'errands' } as AppEvent, tap]

describe('F23: handoff toast and chain line', () => {
  it('agent.handoff shows a toast with the backend phrase and returns after the timer', () => {
    const s = run([hello, handoff])
    expect(s.screen).toBe('remembered')
    const box = rememberedScreen(s).containers.map((c) => c.content)
    expect(box).toContain(copy.handoff.title)
    expect(box).toContain('Inbox handed the task to Errands')
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.rememberedMs }], s).screen).toBe('idle')
  })

  it('S7 of a chained item has the chain line above «now»', () => {
    const s = run(inItem)
    expect(s.screen).toBe('item')
    const page = itemScreen(s)
    const chain = page.containers.find((c) => c.name === 'chain')
    const now = page.containers.find((c) => c.name === 'now')
    expect(chain?.content).toBe('Inbox · Errands · Calendar')
    expect(chain?.brightness).toBe(1)
    expect((chain?.y ?? 0) < (now?.y ?? 0)).toBe(true)
  })

  it('an item that did not come by a chain has no chain line', () => {
    const items = seedItems(NOW).map((i) => {
      const c = { ...i }
      delete c.handed_from_agent
      return c
    })
    const plain = { ...run(inItem), items }
    expect(itemScreen(plain).containers.some((c) => c.name === 'chain')).toBe(false)
  })

  it('the real frame order (handoff, item, handoff, card) ends where it ends without the toast', () => {
    const card = srv({ type: 'card.new', payload: [...seedAgentCards(NOW)][0] as Card })
    const item = srv({ type: 'item.upsert', payload: [...seedItems(NOW)][0] as Item })
    const bare = run([hello, item, card])
    const toasted = run([hello, handoff, item, handoff, card])
    const after = run([{ kind: 'tick', elapsedMs: TIMERS.rememberedMs }], toasted)
    expect(after.screen).toBe(bare.screen)
    expect(after.queue.map((c) => c.id)).toEqual(bare.queue.map((c) => c.id))
  })
})
