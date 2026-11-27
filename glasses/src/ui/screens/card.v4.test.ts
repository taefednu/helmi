import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { fitRows, setBigTextSupport } from '../../lib/bigtext'
import { initialState, reduce, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { mk } from '../fixtures'
import { cardScreen } from './card'
import { BIG_MAX, type ContainerSpec, type PageSpec } from './page'

const NOW = new Date('2026-11-26T10:05:00+05:00')
const LONG =
  'Hello! We are looking at a landing page, a pricing table, a contact form, a blog and a shop; how much would all of it cost, and how soon could you start?'

const open = (queue = [mk(1), mk(2)]): AppState => ({
  ...initialState(),
  screen: 'card',
  queue,
  cardId: queue[0]?.id ?? null,
})
const g = (s: AppState, gesture: 'double_tap' | 'swipe_down'): AppState =>
  reduce(s, { kind: 'gesture', gesture }).state
const hit = (
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h
const by = (p: PageSpec, name: string): ContainerSpec | undefined =>
  p.containers.find((c) => c.name === name)

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

describe("S2' on the v4 grid: incoming as a bold picture", () => {
  const states: [string, AppState][] = [
    ['short', open()],
    ['long', open([mk(1, { incoming: LONG }), mk(2)])],
    ['calendar', open([mk(1, { actions: [] }), mk(2)])],
    ['menu', g(open(), 'double_tap')],
    ['menu next', g(g(open(), 'double_tap'), 'swipe_down')],
  ]

  it.each(['en', 'ru', 'xx'] as const)(
    '%s: character + two tiles <= 4 images, no picture over a text, nothing scrolls',
    (lang: Lang) => {
      setBigTextSupport(true)
      for (const [name, s] of states) {
        setLang(lang)
        const p = fitPage(cardScreen(s, NOW))
        const imgs = p.images ?? []
        expect(
          imgs.map((i) => i.name),
          name,
        ).toEqual(['char', 'big1', 'big2'])
        expect(imgs.length, name).toBeLessThanOrEqual(4)
        for (const i of imgs.slice(1)) {
          expect(i.w, name).toBeLessThanOrEqual(BIG_MAX.w)
          expect(i.h, name).toBeLessThanOrEqual(BIG_MAX.h)
        }
        const over = p.containers.filter((c) => c.content !== '' && imgs.some((i) => hit(c, i)))
        expect(
          over.map((c) => c.name),
          name,
        ).toEqual([])
        expect(p.containers.filter(overflows).map((c) => c.name)).toEqual([])
        expect(by(p, 'msg')).toBeUndefined()
        const ids = [...p.containers.map((c) => c.id), ...imgs.map((i) => i.id)]
        expect(new Set(ids).size).toBe(ids.length)
      }
    },
  )

  it('the two tiles cover the column and carry the same text, shifted by the half width', () => {
    setBigTextSupport(true)
    const [, a, b] = cardScreen(open(), NOW).images ?? []
    expect(a?.x).toBe(156)
    expect((a?.x ?? 0) + (a?.w ?? 0)).toBe(b?.x)
    expect((b?.x ?? 0) + (b?.w ?? 0)).toBe(564)
    expect(a?.bigText?.content).toBe(b?.bigText?.content)
    expect(a?.bigText?.content).toMatch(/^Sam: /)
    expect(a?.bigText?.wrap?.dx).toBe(0)
    expect(b?.bigText?.wrap?.dx).toBe(a?.w)
  })

  it('«I reply:» is its own dim line, the draft is in quotes, the position sits at the right edge', () => {
    setBigTextSupport(true)
    const p = cardScreen(open(), NOW)
    expect(by(p, 'lead')?.content).toBe(copy.card.replyLead)
    expect(by(p, 'lead')?.brightness).toBe(2)
    expect(by(p, 'reply')?.content).toBe(copy.card.replyQuote('Sure'))
    expect(by(p, 'reply')?.brightness).toBe(3)
    expect(by(p, 'hdr')?.content).toBe('Inbox · 1 minute ago'.replace('1 minute', '5 minutes'))
    const pos = by(p, 'pos')
    expect(pos?.content.trim()).toBe('1/2')
    expect((pos?.x ?? 0) + (pos?.w ?? 0)).toBe(564)
    expect(by(cardScreen(open([mk(1)]), NOW), 'pos')).toBeUndefined()
  })

  it('a card without sending (calendar) has no «I reply:» line', () => {
    setBigTextSupport(true)
    expect(by(cardScreen(open([mk(1, { actions: [] })]), NOW), 'lead')).toBeUndefined()
  })

  it('swiping the menu changes only text: same images, same boxes', () => {
    setBigTextSupport(true)
    const a = cardScreen(g(open(), 'double_tap'), NOW)
    const b = cardScreen(g(g(open(), 'double_tap'), 'swipe_down'), NOW)
    expect(b.images).toEqual(a.images)
    const boxes = (p: PageSpec): unknown[] => p.containers.map((c) => ({ ...c, content: '' }))
    expect(boxes(b)).toEqual(boxes(a))
    expect(by(b, 'sel')?.content).not.toBe(by(a, 'sel')?.content)
  })

  it('a long incoming message is cut with «…» and «Show whole» appears in the menu', () => {
    setBigTextSupport(true)
    const s = g(open([mk(1, { incoming: LONG }), mk(2)]), 'double_tap')
    const p = cardScreen(s, NOW)
    const tail = by(p, 'rest')?.content ?? ''
    expect(tail).toContain(copy.card.act.whole)
    const fit = fitRows(LONG, 400, 26, 22, 3, (t, px) => t.length * px * 0.6)
    expect(fit.cut).toBe(true)
    expect(fit.rows).toHaveLength(3)
    expect(fit.rows[2]).toMatch(/…$/)
  })

  it('without canvas it falls back to text: no tiles, the old «msg» container', () => {
    setBigTextSupport(false)
    const p = cardScreen(open(), NOW)
    expect((p.images ?? []).map((i) => i.name)).toEqual(['char'])
    expect(by(p, 'msg')?.content).toContain('Sam')
    expect(by(p, 'lead')).toBeUndefined()
  })
})

describe('fitRows', () => {
  const w = (t: string, px: number): number => t.length * px * 0.6
  it('shrinks the size before cutting and does not cut what fits', () => {
    const short = fitRows('Sam: How much?', 400, 26, 22, 3, w)
    expect(short).toMatchObject({ px: 26, cut: false })
    const mid = fitRows('x '.repeat(40).trim(), 400, 26, 22, 3, w)
    expect(mid.cut).toBe(false)
    expect(mid.px).toBeLessThan(26)
  })
})
