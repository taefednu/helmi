import { describe, expect, it } from 'vitest'
import type { ServerEvent } from '../api/types'
import { APPROVE_GUARD_MS } from '../config'
import { seed, seedAgentCards, seedAgents, seedItems } from '../mocks/seed'
import type { AppEvent } from './events'
import { pageFor } from '../ui/screens'
import { initialState, reduce, type AppState } from './machine'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const run = (events: AppEvent[], from: AppState = initialState('idle')) => {
  let s = from
  const fx: { kind: string }[] = []
  for (const e of events) {
    const r = reduce(s, e)
    s = r.state
    fx.push(...r.effects)
  }
  return { s, fx }
}
const g = (gesture: 'tap' | 'swipe_down'): AppEvent => ({ kind: 'gesture', gesture })
const srv = (event: ServerEvent): AppEvent => ({ kind: 'server', event })
const guard: AppEvent = { kind: 'tick', elapsedMs: APPROVE_GUARD_MS }

const digest = seedAgentCards(NOW).find((c) => c.agent_id === 'digest')
if (!digest) throw new Error('seed has no digest card')
const tiles = seedAgents(NOW).filter((a) => a.id === 'inbox' || a.id === 'digest')
const hello: AppEvent = srv({
  type: 'hello',
  payload: {
    status: seed(NOW).status,
    queue: [...seed(NOW).queue, digest],
    recent: [],
    now: NOW.toISOString(),
    agents: tiles,
    items: seedItems(NOW),
  },
})

describe('custom agent with a pending card (CP4 live fix)', () => {
  it('tap on its tile opens the card and approve decides that card', () => {
    const open = run([hello, g('swipe_down'), g('tap')])
    expect(open.s).toMatchObject({ screen: 'card', cardId: digest.id, agentId: 'digest' })
    const a = run([guard, g('tap')], open.s)
    expect(a.fx).toContainEqual({
      kind: 'decide',
      cardId: digest.id,
      decision: 'approve',
      version: digest.version,
    })
  })

  it('the inbox tile still opens inbox cards only', () => {
    const inbox = run([hello, g('tap')]).s
    expect(inbox.screen).toBe('card')
    expect(inbox.cardId).not.toBe(digest.id)
  })

  it('S2 header shows the agent icon and name; the inbox keeps its header', () => {
    const hdr = (s: AppState) => pageFor(s).containers.find((c) => c.name === 'hdr')?.content
    const char = (s: AppState) => pageFor(s).images?.find((i) => i.name === 'char')?.character?.name
    const own = run([hello, g('swipe_down'), g('tap')]).s
    expect(hdr(own)).toContain(tiles.find((a) => a.id === 'digest')?.name ?? '')
    expect(hdr(own)).toMatch(/^Digest · /) // v4: hero name only under the picture, not in the header
    expect(char(own)).toBe('owl')
    const inbox = run([hello, g('tap')]).s
    expect(hdr(inbox)).toMatch(/·/)
    expect(char(inbox)).toBe('postman')
    // glasses-ux-v2 S2: шапка яркости 2 и у карточки своего агента, и у Входящих
    const hdrB = (s: AppState) => pageFor(s).containers.find((c) => c.name === 'hdr')?.brightness
    expect([hdrB(own), hdrB(inbox)]).toEqual([2, 2])
  })

  it('deleted while we are inside: back to S1', () => {
    const inside = run([hello, g('swipe_down'), g('tap')]).s
    const gone = run([srv({ type: 'agents', payload: { agents: tiles.slice(0, 1) } })], inside).s
    expect(gone.screen).toBe('idle')
    expect(gone.agentId).toBeNull()
  })
})
