import { ImageRawDataUpdateResult } from '@evenrealities/even_hub_sdk'
import { describe, expect, it } from 'vitest'
import type { AgentTile } from '../api/types'
import { seedItems } from '../mocks/seed'
import { initialState, type AppState } from '../state/machine'
import { createRenderer, type RenderBridge } from './render'
import { pageFor } from './screens'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const items = seedItems(NOW)
const mine = items.find((i) => i.agent_id === 'clients')
if (!mine) throw new Error('seed: no item of clients')

const tile = (id: string, avatar?: AgentTile['avatar']): AgentTile => ({
  id,
  name: id,
  icon_key: 'clients',
  line: 'Всё спокойно',
  needs_you: 1,
  ...(avatar && { avatar }),
})
const face = (head: string): AgentTile['avatar'] => ({
  kind: 'built',
  parts: { head, eyes: 'b' },
  seed: 1,
})
const home = (agents: AgentTile[]): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items,
  agents,
})
const builtOnPage = (s: AppState) =>
  (pageFor(s).images ?? []).flatMap((i) => (i.built ? [i.built] : []))

function glasses() {
  const sent: { imageData?: string }[] = []
  const bridge: RenderBridge = {
    createStartUpPageContainer: () => Promise.resolve(0 as never),
    rebuildPageContainer: () => Promise.resolve(true),
    textContainerUpgrade: () => Promise.resolve(true),
    updateImageRawData: (d) => {
      sent.push(d as { imageData?: string })
      return Promise.resolve(ImageRawDataUpdateResult.success)
    },
  }
  return { sent, bridge }
}

describe('F31b-1: the built face of an agent on every screen', () => {
  it("a tile with parts: the built picture is on S1', S6 and S7; a hero tile has none", () => {
    const a = [tile('clients', face('round')), tile('plain')]
    expect(pageFor(home(a)).images?.[0]?.built).toEqual({ head: 'round', eyes: 'b' })
    expect(pageFor(home(a)).images?.[1]?.built).toBeUndefined()
    const at = (screen: 'agent' | 'item'): AppState => ({
      ...home(a),
      screen,
      agentId: 'clients',
      itemIndex: 0,
      items: [{ ...mine, agent_id: 'clients' }],
    })
    expect(builtOnPage(at('agent'))).toEqual([{ head: 'round', eyes: 'b' }])
    expect(builtOnPage(at('item'))).toEqual([{ head: 'round', eyes: 'b' }])
    const hero: AppState = { ...home([tile('clients')]), screen: 'agent', agentId: 'clients' }
    expect(builtOnPage(hero)).toEqual([])
  })

  it('two different faces are two different requests; the next page reuses them', async () => {
    const asked: string[] = []
    const g = glasses()
    const r = createRenderer(g.bridge, pageFor, (parts) => {
      asked.push(JSON.stringify(parts))
      return Promise.resolve('PNG')
    })
    await r.render(home([tile('a', face('round')), tile('b', face('square'))]))
    expect(new Set(asked).size).toBe(2)
    expect(g.sent.filter((d) => d.imageData === 'PNG')).toHaveLength(2)
    const n = asked.length
    await r.render(home([tile('a', face('round'))]))
    expect(asked.length).toBe(n) // the same face at the same size: from the cache
  })

  it('a swipe over the tiles does not send a picture again', async () => {
    const asked: number[] = []
    const g = glasses()
    const r = createRenderer(g.bridge, pageFor, () => {
      asked.push(1)
      return Promise.resolve('PNG')
    })
    const s = home([tile('a', face('round')), tile('b', face('square'))])
    await r.render(s)
    const [fetched, sent] = [asked.length, g.sent.length]
    for (const tileIndex of [1, 0, 1]) await r.render({ ...s, tileIndex })
    expect([asked.length, g.sent.length]).toEqual([fetched, sent])
  })

  it('a failed load: the hero of the agent, never an empty picture', async () => {
    for (const fail of [() => Promise.resolve(null), () => Promise.reject(new Error('net'))]) {
      const g = glasses()
      await createRenderer(g.bridge, pageFor, fail).render(home([tile('a', face('round'))]))
      expect(g.sent.length).toBeGreaterThan(0)
      for (const d of g.sent) expect(d.imageData).toEqual(expect.stringMatching(/.+/))
    }
  })
})
