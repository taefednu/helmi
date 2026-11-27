import { afterEach, describe, expect, it } from 'vitest'
import { PREVIEW_SCREENS, config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { setBigTextSupport, wrapWords } from '../../lib/bigtext'
import { previewEvents, previewStart } from '../../mocks/preview'
import { initialState, reduce, type AppState } from '../../state/machine'
import { pageFor } from './index'
import { hireImageScreen } from './newagent'
import { BIG_MAX, type PageSpec } from './page'

const now = new Date('2026-11-26T10:05:00Z')

const preview = (screen: (typeof PREVIEW_SCREENS)[number]): AppState =>
  previewEvents(screen, now).reduce(
    (st, e) => reduce(st, e).state,
    initialState(previewStart(screen)),
  )

/** Места крупного текста (лимит S21 с 27.11 обычным текстом, шаблон D): [состояние, ключ фразы, имя картинки]. */
const PLACES: [string, () => AppState, string][] = [
  ['trial', () => preview('new_agent'), 'trial'],
  ['hidden', () => preview('inbox_empty'), 'hidden'],
]

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

type Box = { x: number; y: number; w: number; h: number; padding?: number }
/** Текстовые блоки сетки перекрываются полями (27·n + 8 на шаге 27): сравниваем области без padding. */
const overlap = (a: Box, b: Box): boolean => {
  const [pa, pb] = [a.padding ?? 0, b.padding ?? 0]
  return (
    a.x + pa < b.x + b.w - pb &&
    b.x + pb < a.x + a.w - pa &&
    a.y + pa < b.y + b.h - pb &&
    b.y + pb < a.y + a.h - pa
  )
}

function limits(p: PageSpec, label: string): void {
  const imgs = p.images ?? []
  expect(p.containers.length, label).toBeLessThanOrEqual(8)
  expect(imgs.length, label).toBeLessThanOrEqual(4)
  expect(
    p.containers.filter((c) => c.capture),
    label,
  ).toHaveLength(1)
  const all = [...p.containers, ...imgs]
  for (const [i, a] of all.entries())
    for (const b of all.slice(i + 1))
      expect(overlap(a, b), `${label} ${a.name}/${b.name}`).toBe(false)
  for (const i of imgs) {
    expect(i.w, label).toBeLessThanOrEqual(BIG_MAX.w)
    expect(i.h, label).toBeLessThanOrEqual(BIG_MAX.h)
    expect(i.x + i.w <= 576 && i.y + i.h <= 288, `${label} ${i.name} bounds`).toBe(true)
  }
}

describe.each(['en', 'ru'] as const)('big text in three places (%s)', (lang: Lang) => {
  it.each(PLACES)('%s: with canvas the phrase is a picture, limits hold', (_n, make, name) => {
    setBigTextSupport(true)
    setLang(lang)
    const s = make()
    setLang(lang)
    const p = pageFor(s)
    const img = p.images?.find((i) => i.name === name)
    expect(img?.bigText?.content.length).toBeGreaterThan(3)
    limits(p, name)
    // фраза лежит в картинке, а не дублируется текстом
    expect(p.containers.some((c) => c.content.includes(img?.bigText?.content ?? '\u0000'))).toBe(
      false,
    )
  })

  it.each(PLACES)(
    '%s: without canvas the same phrase is an ordinary container',
    (_n, make, name) => {
      setBigTextSupport(false)
      setLang(lang)
      const s = make()
      setLang(lang)
      const p = pageFor(s)
      expect(p.images?.some((i) => i.bigText)).toBeFalsy()
      expect(p.images?.some((i) => i.name === name)).toBeFalsy()
      limits(p, name)
      const phrase = {
        limit: copy.resting.limit,
        trial: copy.newAgent.trial(4, 20),
        hidden: copy.agent.hiddenToday(s.status.hidden_today ?? 0),
      }[name]
      expect(p.containers.some((c) => c.content.includes(phrase ?? ''))).toBe(true)
    },
  )
})

it('the number changes the picture (layout key follows the content)', () => {
  setBigTextSupport(true)
  const s = preview('new_agent')
  const a = pageFor(s).images?.find((i) => i.name === 'trial')?.bigText?.content
  expect(a ?? '').toContain('4')
})

describe('wrapWords', () => {
  const w = (s: string): number => s.length * 10
  it('breaks by words under the width and keeps a long word whole', () => {
    expect(wrapWords('aa bb cc dd', 50, w)).toEqual(['aa bb', 'cc dd'])
    expect(wrapWords('abcdefghij kk', 50, w)).toEqual(['abcdefghij', 'kk'])
    expect(wrapWords('', 50, w)).toEqual([])
  })
})

describe("experiment: S11' hire screen as one frame in 4 tiles (?s11=img)", () => {
  it.each(['en', 'ru'] as const)(
    '%s: 4 tiles cut from 576x288, none under the text menu',
    (lang) => {
      setBigTextSupport(true)
      setLang(lang)
      const s = preview('new_agent')
      setLang(lang)
      const p = hireImageScreen(s)
      expect(p.images?.map((i) => [i.x, i.y, i.w, i.h])).toEqual([
        [0, 0, 288, 144],
        [288, 0, 288, 144],
        // нижний ряд — до меню: картинка поверх текста прятала «Нанять» в симуляторе (замер 27.11)
        [0, 144, 288, 88],
        [288, 144, 288, 88],
      ])
      expect(p.images?.map((i) => i.tile)).toEqual(p.images?.map((i) => ({ x: i.x, y: i.y })))
      expect(new Set(p.images?.map((i) => i.frame)).size).toBe(1)
      expect(p.images?.[0]?.frame?.trial?.n).toBe('4')
      expect(p.images?.[0]?.frame?.trial?.caption).toBe(copy.newAgent.trialOf(20))
      expect(p.containers.map((c) => c.name)).toEqual(['sel', 'rest'])
      expect(p.containers.every((c) => c.y >= 232)).toBe(true)
      limits(p, 's11img')
    },
  )

  it('is off by default: the text version stays', () => {
    setBigTextSupport(true)
    expect(pageFor(preview('new_agent')).containers.some((c) => c.name === 'body')).toBe(true)
  })
})
