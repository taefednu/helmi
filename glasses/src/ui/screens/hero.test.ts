import { describe, expect, it } from 'vitest'
import { seedAgentDraft, seedAgents, seedItems } from '../../mocks/seed'
import { initialState, replyKeyOf, type AppState } from '../../state/machine'
import { mk } from '../fixtures'
import { CHARACTER_KEYS, characterData, characterOf } from '../characters'
import { copy, setLang } from '../../copy'
import { fitPx, textPx } from '../../lib/budget'
import { heroLabelOf, heroOf } from './agent'
import { GRID } from './layout'
import { HERO } from './page'
import { pageFor, type PageSpec } from './index'

/** Экраны с персонажем (ux-v3 §1): картинка в (12, 12), ничего не заходит под неё и к левому краю. */
const NOW = new Date('2026-11-26T15:05:00+05:00')
const draft = seedAgentDraft()
const base = (over: Partial<AppState>): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items: seedItems(NOW),
  agents: seedAgents(),
  ...over,
})
const card = mk(1)

const SCREENS: Record<string, [AppState, 64 | 128]> = {
  'S2 card': [base({ screen: 'card', queue: [card], cardId: 'c1' }), 128],
  'S2 card (Show whole)': [
    base({ screen: 'card', queue: [card], cardId: 'c1', replyKey: replyKeyOf(card), full: true }),
    128,
  ],
  'S6 agent': [base({ screen: 'agent', agentId: 'errands' }), 128],
  'S7 item': [base({ screen: 'item', agentId: 'errands', itemId: 'seed-item-errands-alina' }), 128],
  'S11 question': [
    base({
      screen: 'newagent',
      draft: { id: 'd', ...draft },
      interview: { step: 'ask', q: 0, cursor: 0, answers: [] },
    }),
    128,
  ],
  'S11 rest': [
    base({
      screen: 'newagent',
      draft: { id: 'd', ...draft },
      interview: { step: 'rest', q: 0, cursor: 0, answers: [] },
    }),
    128,
  ],
  'S11 understood': [
    base({
      screen: 'newagent',
      draft: { id: 'd', ...draft, trial: { count: 4 } },
      interview: { step: 'sum', q: 0, cursor: 0, answers: [] },
    }),
    128,
  ],
  'S11 hired': [base({ screen: 'created', hired: { name: 'Клиенты', hero: 'seller' } }), 128],
  'S21 resting': [
    base({ screen: 'idle', status: { ...initialState().status, agent: 'resting' } }),
    128,
  ],
}

const hits = (a: { x: number; y: number; w: number; h: number }, b: typeof a): boolean =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

describe.each(Object.entries(SCREENS))('%s', (_name, [state, size]) => {
  const p: PageSpec = pageFor(state)
  const img = p.images?.[0]
  it(`character ${size}×${size} at (12, 12); at most 4 images; unique ids; one input`, () => {
    expect(img).toMatchObject({ x: 12, y: 12, w: size, h: size })
    expect((p.images ?? []).length).toBeLessThanOrEqual(4)
    expect(p.containers.length).toBeLessThanOrEqual(8)
    const ids = [...p.containers.map((c) => c.id), ...(p.images ?? []).map((i) => i.id)]
    expect(new Set(ids).size).toBe(ids.length)
    expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
  })
  it('no text under the picture; the text column is right of it (the name sits below it)', () => {
    if (!img) throw new Error('no image')
    for (const c of p.containers) {
      if (c.name === 'cname') {
        expect(c.y, c.name).toBeGreaterThanOrEqual(img.y + img.h) // подпись — под картинкой
        continue
      }
      expect(hits(c, img), c.name).toBe(false)
      // Меню действий S2' — строка под всем экраном, от x=12 (эталон ux-v3): в колонке 408 px четыре пункта не помещаются.
      if ((c.name === 'sel' || c.name === 'rest') && c.y >= img.y + img.h + 30) {
        expect(c.x + c.w, c.name).toBeLessThanOrEqual(564)
        continue
      }
      if (c.name === 'hint') continue // подсказка v4 — внизу на всю ширину от x=12
      expect(c.x, c.name).toBeGreaterThanOrEqual(size === 128 ? 156 : img.x + img.w) // колонка ux-v3: x=156…564
      expect(c.y + c.h, c.name).toBeLessThanOrEqual(288)
    }
  })
  it('the asset exists in the size used (a missing PNG would throw at render)', () => {
    if (img?.character) expect(characterData(img.character, img.tone)).toMatch(/^iVBOR/)
  })
})

describe('S1: columns keep a 12 px margin', () => {
  it('no text or picture touches the left edge; up to 3 characters + text', () => {
    const p = pageFor(base({ screen: 'idle' }))
    expect((p.images ?? []).length).toBeLessThanOrEqual(3)
    for (const c of p.containers) expect(c.x, c.name).toBeGreaterThanOrEqual(12)
    for (const i of p.images ?? []) expect(i.x).toBeGreaterThanOrEqual(12)
    for (const c of p.containers) expect(c.x + c.w, c.name).toBeLessThanOrEqual(576 - 12)
  })
})

describe('S17 handoff toast: two small characters', () => {
  const s = base({
    screen: 'remembered',
    remembered: {
      name: '',
      text: 'Inbox handed the task to Errands',
      handoff: { from: 'inbox', to: 'errands' },
    },
  })
  const p = pageFor(s)
  it('64×64 for each agent (Postman → Negotiator), inside the frame, <= 4 images', () => {
    expect(p.images?.map((i) => [i.w, i.h, i.character?.name])).toEqual([
      [64, 64, 'postman'],
      [64, 64, 'negotiator'],
      [20, 20, undefined], // стрелка передачи между ними
    ])
    const frame = p.containers.find((c) => c.name === 'frame')
    for (const i of p.images ?? []) {
      expect(i.x).toBeGreaterThanOrEqual(frame?.x ?? 0)
      expect(i.x + i.w).toBeLessThanOrEqual((frame?.x ?? 0) + (frame?.w ?? 0))
      expect(i.y + i.h).toBeLessThanOrEqual((frame?.y ?? 0) + (frame?.h ?? 0))
    }
  })
  it('the text does not go under the pictures', () => {
    for (const c of p.containers.filter((x) => x.name !== 'frame'))
      for (const i of p.images ?? []) expect(hits(c, i), c.name).toBe(false)
  })
  it('the «remembered» toast stays without pictures', () => {
    const r = pageFor(
      base({ screen: 'remembered', remembered: { name: 'Клиенты', text: 'Писать сухо' } }),
    )
    expect(r.images ?? []).toEqual([])
  })
})

describe('one character per agent on every screen (T07)', () => {
  const charOf = (p: PageSpec): string[] =>
    (p.images ?? []).flatMap((i) => (i.character ? [i.character.name] : []))

  it('every hero name fits the 120 px column under the picture without an ellipsis (en, ru)', () => {
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      for (const k of CHARACTER_KEYS) {
        const label = copy.characters[k]
        expect(textPx(label), `${lang} ${k}`).toBeLessThanOrEqual(HERO.size - 2 * GRID.pad)
        expect(fitPx(label, HERO.size - 2 * GRID.pad), `${lang} ${k}`).toBe(label)
      }
    }
    setLang('ru')
  })

  it('clients and pitcher have the same character on S1, S6 and S7', () => {
    for (const [id, hero] of [
      ['clients', 'seller'],
      ['pitcher', 'scout'],
    ] as const) {
      const tile = seedAgents().find((a) => a.id === id)
      if (!tile) throw new Error(id)
      const item = seedItems(NOW).find((i) => i.agent_id === id)
      expect(characterOf(tile)).toBe(hero)
      expect(charOf(pageFor(base({ screen: 'agent', agentId: id })))).toEqual([hero])
      if (item && id === 'clients')
        // у питчера S7 — телесуфлёр, без персонажа
        expect(charOf(pageFor(base({ screen: 'item', agentId: id, itemId: item.id })))).toEqual([
          hero,
        ])
      expect(charOf(pageFor(base({ screen: 'idle', agents: [tile] })))).toContain(hero)
    }
  })

  it('an agent missing from the tile list keeps its built-in hero (icon_key is not lost)', () => {
    expect(heroOf(base({ screen: 'agent', agentId: 'clients', agents: [] }))).toBe('seller')
    expect(heroOf(base({ screen: 'agent', agentId: 'pitcher', agents: [] }))).toBe('scout')
  })

  it('the label: built-in agent shows the hero name, own agent shows its own name', () => {
    const first = seedAgents()[0]
    if (!first) throw new Error('no seed agents')
    const own = { ...first, id: 'a-own', name: 'Бухгалтер', icon_key: 'generic' as const }
    expect(heroLabelOf(base({ screen: 'agent', agentId: 'a-own', agents: [own] }))).toBe(
      'Бухгалтер',
    )
    expect(heroLabelOf(base({ screen: 'agent', agentId: 'clients' }))).toBe(copy.characters.seller)
  })
})
