import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { setBigTextSupport } from '../../lib/bigtext'
import { initialState, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { COLS, GRID, ZONE, rowY } from './layout'
import { BIG_MAX, type PageSpec } from './page'
import { doneScreen } from './done'

const S: AppState = {
  ...initialState(),
  screen: 'done',
  doneSummary: ['Sent to Sam', 'Event: Thu 15:05'],
  nowMs: Date.parse('2026-11-26T15:05:00+05:00'),
}
const hit = (
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

describe("S3 on the v4 grid: bold check-mark 'Done' picture", () => {
  it.each(['en', 'ru', 'xx'] as const)(
    '%s: one picture, no character, none over a text, nothing scrolls',
    (lang: Lang) => {
      setLang(lang)
      setBigTextSupport(true)
      const p: PageSpec = fitPage(doneScreen(S))
      const imgs = p.images ?? []
      expect(imgs.map((i) => i.name)).toEqual(['big1'])
      const img = imgs[0]
      expect(img?.w).toBeLessThanOrEqual(BIG_MAX.w)
      expect(img?.h).toBeLessThanOrEqual(BIG_MAX.h)
      expect(img?.x).toBe(COLS.full.x)
      expect(img?.y).toBe(rowY(0))
      expect(img?.bigText?.content).toBe(copy.done.title)
      expect(img?.bigText?.check).toBe(true)
      expect(img?.bigText?.px).toBe(48)
      expect(p.containers.filter((c) => c.content !== '' && imgs.some((i) => hit(c, i)))).toEqual(
        [],
      )
      expect(p.containers.filter(overflows).map((c) => c.name)).toEqual([])
      expect(p.containers.filter((c) => c.capture).map((c) => c.name)).toEqual(['hint'])
      const lines = p.containers.find((c) => c.name === 'lines')
      expect(lines?.x).toBe(COLS.full.x)
      expect(lines?.y).toBe(rowY(3))
      expect(lines?.brightness).toBe(3)
      expect((lines?.y ?? 0) + (lines?.h ?? 0)).toBeLessThanOrEqual(ZONE.foot.y)
      const hint = p.containers.find((c) => c.name === 'hint')
      expect([hint?.y, hint?.h, hint?.brightness]).toEqual([GRID.foot.y, GRID.foot.h, 1])
      expect(hint?.content).toBe(copy.done.hint)
      expect(p.containers.length).toBeLessThanOrEqual(8)
    },
  )

  it('summary lines keep their data', () => {
    setLang('en')
    setBigTextSupport(true)
    const lines = doneScreen(S).containers.find((c) => c.name === 'lines')
    expect(lines?.content).toBe('Sent to Sam\nEvent: Thu 15:05')
  })

  it('no canvas: a text title with the check glyph, no pictures over text', () => {
    setLang('ru')
    setBigTextSupport(false)
    const p = fitPage(doneScreen(S))
    expect((p.images ?? []).some((i) => i.bigText)).toBe(false)
    const title = p.containers.find((c) => c.name === 'title')
    expect(title?.content).toContain(copy.done.title)
    expect(p.containers.filter(overflows).map((c) => c.name)).toEqual([])
  })
})
