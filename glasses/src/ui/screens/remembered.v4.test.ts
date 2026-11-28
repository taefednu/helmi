import { readFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang } from '../../copy'
import { initialState, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { mk } from '../fixtures'
import { cardScreen } from './card'
import { pageFor } from './index'
import { rememberedScreen } from './remembered'
import { GRID } from './layout'

const NOW = new Date('2026-11-26T10:05:00+05:00')
const handoff: AppState = {
  ...initialState(),
  screen: 'remembered',
  remembered: {
    name: '',
    text: 'Inbox handed the task to Errands',
    handoff: { from: 'inbox', to: 'errands' },
  },
}
const plain: AppState = {
  ...initialState(),
  screen: 'remembered',
  remembered: { name: 'Mia', text: 'Prefers mornings' },
}
const errand: AppState = {
  ...initialState(),
  screen: 'card',
  queue: [mk(1, { actions: [] })],
  cardId: 'c1',
}

afterEach(() => setLang(config.lang))

describe('S17 handoff toast and S2 without a menu on the grid', () => {
  it.each(['remembered.ts', 'card.ts'])('%s: no x/y/w/h number literals', (f) => {
    const src = readFileSync(new URL(f, import.meta.url), 'utf8')
    expect([...src.matchAll(/\b(?:x|y|w|h)\s*:\s*-?\d/g)].map((m) => m[0])).toEqual([])
  })

  it.each(['en', 'ru', 'xx'] as const)(
    '%s: nothing overflows, one capture, bodies on the 27 px step',
    (lang) => {
      for (const [name, s] of [
        ['handoff', handoff],
        ['plain', plain],
        ['card', errand],
      ] as const) {
        setLang(lang)
        const p = fitPage(s === errand ? cardScreen(s, NOW) : rememberedScreen(s))
        expect(
          p.containers.filter(overflows).map((c) => c.name),
          name,
        ).toEqual([])
        expect(
          p.containers.filter((c) => c.capture),
          name,
        ).toHaveLength(1)
        for (const c of p.containers.filter((x) =>
          ['title', 'lines', 'who', 'msg', 'reply'].includes(x.name),
        ))
          expect((c.y - GRID.bodyY) % GRID.step, `${name}/${c.name}`).toBe(0)
      }
    },
  )

  it('the handoff toast keeps the two characters and the arrow, no frame', () => {
    const p = rememberedScreen(handoff)
    expect(p.images?.map((i) => i.w)).toEqual([64, 64, 20])
    expect(p.containers.find((c) => c.name === 'title')?.content).toBe(copy.handoff.title)
    expect(p.containers.some((c) => c.name === 'frame')).toBe(false)
  })

  it('S1 toast with nobody waiting has no «waiting» line', () => {
    const s = {
      ...initialState(),
      screen: 'idle' as const,
      status: { ...initialState().status, incoming: 1, incoming_from: 'Sam' },
    }
    const toast = pageFor(s).containers.find((c) => c.name === 'toast')
    expect(toast?.content).toBe(copy.idle.incoming(1, 'Sam'))
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      const all = pageFor(s).containers.find((c) => c.name === 'toast')?.content
      expect(all).not.toContain(copy.idle.waiting(0))
      expect(all).toBeTruthy()
    }
  })
})
