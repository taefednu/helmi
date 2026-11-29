import { readFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { CARD_BIG, boldWidth, fitRows, setBigTextSupport } from '../../lib/bigtext'
import { CARD_LINE } from '../reply'
import { seedAgents, seedItems } from '../../mocks/seed'
import { initialState, promptChunks, reduce, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { createRenderer, type RenderBridge } from '../render'
import { COLS, GRID } from './layout'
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
          expect(i.bigText?.maxLines).toBeLessThanOrEqual(2)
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
    expect(by(p, 'detail')?.content).toBe('But you have the gym then. You are free after\n16:00.') // act есть — меню называет действие, вопрос в деталь не дублируется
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

  it('swiping the menu moves the frame: same images, same boxes outside the menu row', () => {
    setBigTextSupport(true)
    const s = open('seed-item-errands-alina')
    const a = itemScreen(s)
    const next = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    expect(next.itemAt?.at).toBe(1)
    const b = itemScreen(next)
    expect(b.images).toEqual(a.images)
    const boxes = (p: PageSpec): unknown[] =>
      p.containers
        .filter((c) => !['pre', 'sel', 'rest'].includes(c.name))
        .map((c) => ({ ...c, content: '' }))
    expect(boxes(b)).toEqual(boxes(a))
    expect(by(b, 'sel')?.content).not.toBe(by(a, 'sel')?.content)
  })

  it.each(['en', 'ru'] as const)(
    '%s: a gist that does not fit one line takes two, so the time is not lost',
    (lang) => {
      setBigTextSupport(true)
      setLang(lang)
      const now = 'Alina предлагает встречу в субботу в 14:00 в спортзале. Свободен позже.'
      const long = items.map((i) => ({ ...i, now }))
      const p = itemScreen(open('seed-item-errands-alina', { items: long }))
      const tiles = (p.images ?? []).filter((i) => i.bigText)
      expect(tiles[0]?.bigText?.content).toContain('14:00')
      expect(tiles[0]?.bigText?.content).not.toContain('…')
      expect(tiles[0]?.bigText?.maxLines).toBe(2)
      const lines = fitRows(
        tiles[0]?.bigText?.content ?? '',
        CARD_LINE,
        CARD_BIG.minPx,
        CARD_BIG.minPx,
        2,
        boldWidth,
      )
      expect(lines.cut).toBe(false)
      // две строки кегля minPx не вылезают за картинку
      expect(Math.ceil(2 * CARD_BIG.minPx * 1.15)).toBeLessThanOrEqual(tiles[0]?.h ?? 0)
      expect(p.containers.filter(overflows)).toEqual([])
    },
  )

  it.each(['en', 'ru'] as const)(
    '%s: a failed item has a short title and the reason in the detail',
    (lang) => {
      setBigTextSupport(true)
      setLang(lang)
      const p = itemScreen(open('seed-item-clients-invoice', { items: seedItems(NOW) }))
      const gist = (p.images ?? []).find((i) => i.bigText)?.bigText?.content
      expect(gist).toBe(lang === 'en' ? 'Could not send' : 'Не получилось отправить')
      expect(by(p, 'detail')?.content).toContain('Telegram')
      expect(by(p, 'detail')?.content).not.toContain(':')
    },
  )

  it.each([
    [
      'en',
      'Alina suggests moving our Saturday meeting with the whole team to Thursday evening. Free later.',
    ],
    ['ru', 'Alina предлагает перенести субботнюю встречу на четверг вечером. Свободен позже.'],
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

describe('S14 prompter on the v4 grid', () => {
  const pitch = (chunk = 0): AppState =>
    open('seed-item-pitcher-pitch', { agentId: 'pitcher', chunk })

  it.each(['en', 'ru', 'xx'] as const)(
    '%s: every chunk: header + clock, body from x=16 on 27 px steps, hint in the foot, no overflow, no images',
    (lang: Lang) => {
      setLang(lang)
      const total = promptChunks(pitch()).length
      expect(total).toBeGreaterThan(2)
      for (let k = 0; k < total; k++) {
        const p = fitPage(itemScreen(pitch(k)))
        const name = `chunk ${k}`
        expect(p.images ?? [], name).toEqual([])
        expect(by(p, 'hdr')?.y, name).toBe(GRID.head.y)
        expect(by(p, 'hdr')?.h, name).toBe(GRID.head.h)
        expect(by(p, 'time'), name).toBeDefined()
        const body = by(p, 'lines')
        expect(body?.x, name).toBe(COLS.full.x)
        expect(body?.y, name).toBe(GRID.bodyY)
        expect(((body?.y ?? 0) - GRID.bodyY) % GRID.step, name).toBe(0)
        expect((body?.y ?? 0) + (body?.h ?? 0), name).toBeLessThanOrEqual(GRID.foot.y)
        const hint = by(p, 'hint')
        expect(hint?.y, name).toBe(GRID.foot.y)
        expect(hint?.h, name).toBe(GRID.foot.h)
        expect(hint?.capture, name).toBe(true)
        expect(
          p.containers.filter((c) => c.capture),
          name,
        ).toHaveLength(1)
        expect(
          p.containers.filter(overflows).map((c) => c.name),
          name,
        ).toEqual([])
        expect(p.containers.length, name).toBeLessThanOrEqual(8)
      }
    },
  )

  it('the prompter branch holds no coordinate literals and no old icon', () => {
    const src = readFileSync(new URL('./item.ts', import.meta.url), 'utf8')
    const fn = /function prompterScreen[\s\S]*?\n}\n/.exec(src)?.[0] ?? ''
    expect(fn).toContain('messagePage')
    expect(fn).not.toMatch(/\b(x|y|w|h):/)
    expect(fn).not.toMatch(/icon|images/)
  })

  it('swipe only changes text: no rebuild, no image sent', async () => {
    let s = pitch()
    const calls: string[] = []
    const bridge: RenderBridge = {
      createStartUpPageContainer: () => Promise.resolve(0 as never),
      rebuildPageContainer: () => (calls.push('rebuild'), Promise.resolve(true)),
      textContainerUpgrade: () => (calls.push('upgrade'), Promise.resolve(true)),
      updateImageRawData: () => (calls.push('image'), Promise.resolve(0 as never)),
    }
    const r = createRenderer(bridge)
    await r.render(s)
    calls.length = 0
    s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    expect(s.chunk).toBe(1)
    await r.render(s)
    expect(calls).not.toContain('rebuild')
    expect(calls).not.toContain('image')
    expect(calls).toContain('upgrade')
  })
})
