import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { setBigTextSupport } from '../../lib/bigtext'
import { previewEvents, previewStart } from '../../mocks/preview'
import { initialState, reduce, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { layoutKey } from '../render'
import { COLS, GRID, rowY } from './layout'
import { bigLead } from './lead'
import { BIG_MAX, type PageSpec } from './page'
import { pageFor } from './index'

const NOW = Date.parse('2026-11-26T15:05:00+05:00')
const base = initialState('idle')
const hit = (
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

const catchUp = (): AppState => {
  const at = new Date('2026-11-26T10:05:00Z')
  return previewEvents('catch_up', at).reduce(
    (s, e) => reduce(s, e).state,
    initialState(previewStart('catch_up')),
  )
}

const thinking = (): AppState => ({
  ...base,
  screen: 'thinking',
  nowMs: NOW,
  steps: ['Reading the chat'],
})
const listening = (): AppState => ({
  ...base,
  screen: 'listening',
  nowMs: NOW,
  level: 0.05,
  listening: { via: 'hold', purpose: 'command', returnTo: 'idle' },
})
const pairing = (): AppState => ({
  ...initialState('pairing'),
  nowMs: NOW,
  pairing: { code: '482916', url: null },
})
const resting = (): AppState => ({
  ...base,
  nowMs: NOW,
  status: { ...base.status, agent: 'resting' },
})

const screens: Record<string, () => AppState> = {
  thinking,
  thinkingAgent: () => ({
    ...thinking(),
    actingItem: 'x',
    items: [{ id: 'x', title: 'Pitch deck for the Tashkent investor meeting' } as never],
  }),
  listening,
  listeningHome: () => ({
    ...listening(),
    listening: { via: 'menu', purpose: 'command', returnTo: 'idle', context: 'home' },
  }),
  resting,
  pairing,
  catchUp,
}

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

describe('state screens on the v4 grid', () => {
  describe.each(Object.keys(screens))('%s', (name) => {
    const make = (): AppState => (screens[name] as () => AppState)()

    it.each(['en', 'ru', 'xx'] as const)(
      '%s: big phrase is a picture, ≤ 4 pictures, none over a text, nothing scrolls, one input',
      (lang: Lang) => {
        setLang(lang)
        setBigTextSupport(true)
        const p: PageSpec = fitPage(pageFor(make()))
        const imgs = p.images ?? []
        const big = imgs.filter((i) => i.bigText)
        expect(big.length).toBeGreaterThan(0)
        expect(imgs.length).toBeLessThanOrEqual(4)
        for (const i of big) {
          expect(i.w).toBeLessThanOrEqual(BIG_MAX.w)
          expect(i.h).toBeLessThanOrEqual(BIG_MAX.h)
        }
        expect(p.containers.filter((c) => c.content !== '' && imgs.some((i) => hit(c, i)))).toEqual(
          [],
        )
        expect(p.containers.filter(overflows).map((c) => c.name)).toEqual([])
        expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
        expect(p.containers.length).toBeLessThanOrEqual(8)
      },
    )

    it('no canvas: no big pictures, text only, still no scrolling', () => {
      setBigTextSupport(false)
      const p = fitPage(pageFor(make()))
      expect((p.images ?? []).some((i) => i.bigText)).toBe(false)
      expect(p.containers.filter(overflows).map((c) => c.name)).toEqual([])
    })
  })

  it('S9: «Thinking…» sits at row 0, the steps start under it', () => {
    setLang('en')
    setBigTextSupport(true)
    const p = pageFor(thinking())
    const img = p.images?.[0]
    expect(img?.bigText?.content).toBe(copy.thinking.title)
    expect([img?.x, img?.y]).toEqual([COLS.full.x, rowY(0)])
    const lines = p.containers.find((c) => c.name === 'lines')
    expect(lines?.y).toBeGreaterThanOrEqual(rowY(3))
  })

  it('S20: the code is a 56 px picture, waiting stays text', () => {
    setLang('en')
    setBigTextSupport(true)
    const p = pageFor(pairing())
    expect(p.images?.[0]?.bigText?.px).toBe(56)
    expect(p.images?.[0]?.bigText?.content).toBe('4 8 2 9 1 6')
    const w = pageFor({ ...initialState('pairing'), nowMs: NOW })
    expect(w.images ?? []).toEqual([])
    expect(w.containers.find((c) => c.name === 'title')?.content).toBe(copy.pairing.waiting)
  })

  it('S21: the sleeping postman stays, the limit title is a picture beside him', () => {
    setLang('en')
    setBigTextSupport(true)
    const p = pageFor(resting())
    expect(p.images?.[0]?.character).toMatchObject({ name: 'postman', frame: 'sleep' })
    expect(p.images?.some((i) => i.bigText?.content === copy.resting.limit)).toBe(true)
  })

  it('S15: the question is a picture, the hero stays, the lock glyph leads the gist', () => {
    setLang('en')
    setBigTextSupport(true)
    const p = pageFor(catchUp())
    expect(p.images?.some((i) => i.bigText?.content === copy.card.catchUp.act)).toBe(true)
    expect(p.images?.some((i) => i.character)).toBe(true)
    expect(p.images?.some((i) => i.glyph)).toBe(true)
    expect(p.containers.find((c) => c.name === 'hint')?.content).toBe(copy.card.catchUp.hint)
  })

  // Живое (уровень голоса, шаги, «ещё думаю») — только текст: раскладка и картинки те же, render шлёт textContainerUpgrade.
  it('live updates keep the same layout key: only text changes', () => {
    setLang('en')
    setBigTextSupport(true)
    const key = (s: AppState): string => layoutKey(fitPage(pageFor(s)), '')
    expect(key({ ...listening(), level: 0.3 })).toBe(key({ ...listening(), level: 0.01 }))
    expect(key({ ...thinking(), steps: ['a', 'b'], slow: true })).toBe(key(thinking()))
  })
})

describe('bigLead height', () => {
  afterEach(() => setBigTextSupport(undefined))
  it('a two-line lead gets rows for both lines (S10 «Скажи, какой агент нужен» was cut in half)', () => {
    setBigTextSupport(true)
    const cases: [number, number][] = [
      [48, 2],
      [36, 2],
      [48, 1],
    ]
    for (const [px, lines] of cases) {
      const b = bigLead('x', px, { maxLines: lines })
      expect((typeof b?.rows === 'number' ? b.rows : 0) * GRID.step).toBeGreaterThanOrEqual(
        lines * px * 1.15,
      )
    }
  })
})
