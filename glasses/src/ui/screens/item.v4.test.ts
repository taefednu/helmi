import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { CARD_BIG, boldWidth, fitRows, setBigTextSupport } from '../../lib/bigtext'
import { CARD_LINE } from '../reply'
import { seedAgents, seedItems } from '../../mocks/seed'
import { initialState, reduce, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { itemScreen } from './item'
import { BIG_MAX, SEL_BORDER, type ContainerSpec, type PageSpec } from './page'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const items = seedItems(NOW)
const open = (id: string, over: Partial<AppState> = {}): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items,
  agents: seedAgents(NOW),
  screen: 'item',
  agentId: items.find((i) => i.id === id)?.agent_id ?? 'errands',
  itemId: id,
  ...over,
})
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

describe('S7 on the v4 grid: the gist as a bold one-line picture', () => {
  it.each(['en', 'ru', 'xx'] as const)(
    '%s: every item state, <= 4 images, no picture over a text, nothing scrolls',
    (lang: Lang) => {
      setBigTextSupport(true)
      setLang(lang)
      for (const it of items) {
        const p = fitPage(itemScreen(open(it.id)))
        const imgs = p.images ?? []
        const name = `${it.id} ${it.state}`
        const tiles = imgs.filter((i) => i.bigText)
        expect(imgs.length, name).toBeLessThanOrEqual(4)
        expect(tiles.length, name).toBeLessThanOrEqual(2)
        for (const i of tiles) {
          expect(i.w).toBeLessThanOrEqual(BIG_MAX.w)
          expect(i.h).toBeLessThanOrEqual(BIG_MAX.h)
          expect(i.bigText?.maxLines).toBe(1)
        }
        const over = p.containers.filter((c) => c.content !== '' && imgs.some((i) => hit(c, i)))
        expect(
          over.map((c) => c.name),
          name,
        ).toEqual([])
        expect(
          p.containers.filter(overflows).map((c) => c.name),
          name,
        ).toEqual([])
        expect(p.containers.length, name).toBeLessThanOrEqual(8)
        expect(
          p.containers.filter((c) => c.capture),
          name,
        ).toHaveLength(1)
        const ids = [...p.containers.map((c) => c.id), ...imgs.map((i) => i.id)]
        expect(new Set(ids).size, name).toBe(ids.length)
      }
    },
  )

  it('layout of the reference item: hero, header, chain, gist tiles, detail, all three menu items', () => {
    setBigTextSupport(true)
    setLang('en')
    const p = itemScreen(open('seed-item-errands-alina'))
    const imgs = p.images ?? []
    expect(imgs.map((i) => i.name)).toEqual(expect.arrayContaining(['char', 'big1', 'big2']))
    const [a, b] = imgs.filter((i) => i.bigText)
    expect(a?.x).toBe(156)
    expect((a?.x ?? 0) + (a?.w ?? 0)).toBe(b?.x)
    expect((b?.x ?? 0) + (b?.w ?? 0)).toBe(564)
    expect(a?.bigText?.content).toBe('Alina suggests Saturday 14:00')
    expect(by(p, 'detail')?.content).toBe('But you have the gym then. You are free after\n16:00.')
    expect(by(p, 'hdr')?.content).toBe('Errands · Alina')
    expect(by(p, 'chain')).toBeDefined()
    expect(by(p, 'was')).toBeUndefined()
    expect(by(p, 'now')).toBeUndefined()
    // menu in one row at the bottom: all three items visible, the selected one framed
    const sel = by(p, 'sel')
    const rest = by(p, 'rest')
    expect(sel?.y).toBe(244)
    expect(sel?.borderWidth).toBe(SEL_BORDER)
    expect(sel?.content).toContain(copy.agent.act('Offer 16:30'))
    expect(rest?.content).toContain(copy.card.act.edit)
    expect(rest?.content).toContain(copy.card.act.back)
  })

  it('swiping the menu changes only text: same images, same boxes', () => {
    setBigTextSupport(true)
    const s = open('seed-item-errands-alina')
    const a = itemScreen(s)
    const next = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    expect(next.itemAt?.at).toBe(1)
    const b = itemScreen(next)
    expect(b.images).toEqual(a.images)
    const boxes = (p: PageSpec): unknown[] => p.containers.map((c) => ({ ...c, content: '' }))
    expect(boxes(b)).toEqual(boxes(a))
    expect(by(b, 'sel')?.content).not.toBe(by(a, 'sel')?.content)
  })

  it.each([
    ['en', 'Alina suggests moving our Saturday meeting to Thursday evening. Free later.'],
    ['ru', 'Alina предлагает перенести нашу субботнюю встречу на четверг вечером. Свободен позже.'],
  ] as const)(
    '%s: a gist cut with «…» is not repeated in the detail, which goes on from the cut',
    (lang, now) => {
      setBigTextSupport(true)
      setLang(lang)
      const long = items.map((i) => ({ ...i, now }))
      const p = itemScreen(open('seed-item-errands-alina', { items: long }))
      const gist = (p.images ?? []).find((i) => i.bigText)?.bigText?.content ?? ''
      const detail = (by(p, 'detail')?.content ?? '').replace(/\s+/g, ' ')
      // картинка режет суть «…»; видимое начало (без «…») в детали не повторяется, остаток и второе предложение — есть
      const seen = fitRows(gist, CARD_LINE, CARD_BIG.px, CARD_BIG.minPx, 1, boldWidth).rows[0] ?? ''
      expect(seen.endsWith('…')).toBe(true)
      expect(detail).not.toContain(seen.slice(0, -1).trim().split(' ').slice(0, 3).join(' '))
      expect(detail).toContain(lang === 'en' ? 'Free later' : 'Свободен позже')
    },
  )

  it('without canvas it falls back to text: no tiles, the old «was» and «now»', () => {
    setBigTextSupport(false)
    const p = itemScreen(open('seed-item-errands-alina'))
    expect((p.images ?? []).filter((i) => i.bigText)).toEqual([])
    expect(by(p, 'now')).toBeDefined()
    expect(by(p, 'msg')).toBeUndefined()
  })
})
