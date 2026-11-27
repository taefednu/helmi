import { describe, expect, it } from 'vitest'
import { initialState, type AppState } from '../../state/machine'
import { mk } from '../fixtures'
import { cardScreen } from './card'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const tile = { id: 'digest', name: 'Digest', icon_key: 'digest', line: '', needs_you: 1 }
const hero = (s: AppState): string | undefined => cardScreen(s, NOW).images?.[0]?.character?.name
const open = (agentId: string | null, agent_id?: string): AppState => {
  const c = mk(1, agent_id === undefined ? {} : { agent_id })
  return {
    ...initialState(),
    screen: 'card',
    agents: [tile as never],
    queue: [c],
    cardId: c.id,
    agentId,
    errandItem: { id: 'i1', card_id: c.id } as never,
  }
}

describe("S2': hero follows the card's agent, not the opened one", () => {
  it('an errand-opened digest card shows the owl even when the inbox is open', () => {
    expect(hero(open('inbox', 'digest'))).toBe('owl')
  })
  it('an errand-opened inbox card shows the postman even when digest is open', () => {
    expect(hero(open('digest'))).toBe('postman')
  })
})
