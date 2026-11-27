import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { setBigTextSupport } from '../../lib/bigtext'
import { initialState, type AppState } from '../../state/machine'
import { overflows } from '../fit'
import { COLS, GRID, ZONE, rowY } from './layout'
import { BIG_MAX, type PageSpec } from './page'
import { pageFor } from './index'

const base: AppState = { ...initialState(), nowMs: Date.parse('2026-11-26T15:05:00+05:00') }
const receipt = (status: 'loading' | 'ready' | 'missing'): AppState['receipt'] => ({
  id: 'r1',
  status,
  data: null,
})
/** Экран → состояние, главная фраза крупно (если она есть) и левый край колонки. */
const CASES: Record<string, { s: AppState; big?: () => string; x: number }> = {
  undone: { s: { ...base, screen: 'undone' }, big: () => copy.sending.undone, x: COLS.full.x },
  stopped: { s: { ...base, screen: 'stopped' }, big: () => copy.stopped, x: COLS.full.x },
  failed: {
    s: { ...base, screen: 'failed', failureText: 'Not found', retryId: 'c1' },
    big: () => copy.failed.title,
    x: COLS.full.x,
  },
  offline: { s: { ...base, screen: 'offline' }, big: () => copy.offline.title, x: COLS.full.x },
  receiptMissing: {
    s: { ...base, screen: 'receipt', receipt: receipt('missing') },
    big: () => copy.receipt.missing,
    x: COLS.full.x,
  },
  remembered: {
    s: { ...base, screen: 'remembered', remembered: { name: 'Mia', text: 'Prefers mornings' } },
    big: () => copy.remembered.title('Mia'),
    x: COLS.full.x,
  },
  created: {
    s: { ...base, screen: 'created', hired: { name: 'Clients', hero: null } },
    big: () => copy.newAgent.hired('Clients'),
    x: COLS.side.x,
  },
  // Главное на экране меняется (секунды, страница ответа, данные чека): остаётся текстом, без картинки-фразы.
  sending: { s: { ...base, screen: 'sending', undoLeftMs: 3200 }, x: COLS.full.x },
  receiptLoading: {
    s: { ...base, screen: 'receipt', receipt: receipt('loading') },
    x: COLS.full.x,
  },
}
const hit = (
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

describe('message screens on the v4 grid (S5, S8, S12, S16)', () => {
  for (const [name, c] of Object.entries(CASES))
    it.each(['en', 'ru', 'xx'] as const)(
      `${name} %s: layout, pictures, no scroll`,
      (lang: Lang) => {
        setLang(lang)
        setBigTextSupport(true)
        const p: PageSpec = pageFor(c.s)
        const all = p.images ?? []
        const imgs = all.filter((i) => i.bigText)
        expect(all.length).toBeLessThanOrEqual(4)
        expect(p.containers.length).toBeLessThanOrEqual(8)
        expect(p.containers.filter((t) => t.capture)).toHaveLength(1)
        // ни одна картинка не над текстовым контейнером с текстом
        expect(
          p.containers
            .filter((t) => t.content !== '' && all.some((i) => hit(t, i)))
            .map((t) => t.name),
        ).toEqual([])
        expect(p.containers.filter(overflows).map((t) => t.name)).toEqual([])
        // шапка обычным регистром на y=4 и часы справа
        expect(p.containers.find((t) => t.name === 'hdr')?.y).toBe(GRID.head.y)
        expect(p.containers.some((t) => t.name === 'time')).toBe(true)
        for (const t of p.containers.filter(
          (t) => !['cname', 'hdr', 'time', 'hint'].includes(t.name),
        ))
          expect(t.y + t.h, t.name).toBeLessThanOrEqual(ZONE.foot.y)
        if (c.big) {
          expect(imgs.map((i) => i.name)).toEqual(['big1', 'big2'])
          for (const i of imgs) {
            expect(i.w).toBeLessThanOrEqual(BIG_MAX.w)
            expect(i.h).toBeLessThanOrEqual(BIG_MAX.h)
            expect(i.y).toBe(rowY(0))
            expect(i.bigText?.content).toBe(c.big())
            expect(i.bigText?.maxLines).toBe(1)
          }
          expect(imgs[0]?.x).toBe(c.x)
          expect(p.containers.some((t) => t.name === 'title')).toBe(false)
        } else expect(imgs).toEqual([])
      },
    )

  it('no canvas: the phrase is a text title, nothing breaks', () => {
    setBigTextSupport(false)
    for (const [name, c] of Object.entries(CASES)) {
      const p = pageFor(c.s)
      expect(
        (p.images ?? []).some((i) => i.bigText),
        name,
      ).toBe(false)
      expect(
        p.containers.filter((t) => t.capture),
        name,
      ).toHaveLength(1)
      expect(
        p.containers.filter(overflows).map((t) => t.name),
        name,
      ).toEqual([])
      if (c.big) expect(p.containers.map((t) => t.content).join('\n'), name).toContain(c.big())
    }
  })

  it('a handed-over task keeps the two characters and the arrow (3 pictures, no big phrase)', () => {
    setBigTextSupport(true)
    const p = pageFor({
      ...base,
      screen: 'remembered',
      remembered: { name: 'Mia', text: 'Done', handoff: { from: 'inbox', to: 'calendar' } },
    })
    expect(p.images).toHaveLength(3)
    expect((p.images ?? []).some((i) => i.bigText)).toBe(false)
  })
})
