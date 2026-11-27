import { readFileSync } from 'node:fs'
import { afterEach, describe, expect, it } from 'vitest'
import { PREVIEW_SCREENS, config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { previewEvents, previewStart } from '../../mocks/preview'
import { initialState, reduce } from '../../state/machine'
import { COLS, GRID, ZONE } from './layout'
import { pageFor } from './index'

const now = new Date('2026-11-26T10:05:00Z')
/** Экраны прототипа сетки (S1', S2', S7, S6' пустые Входящие, S3) и тост входящего на главном. */
const PROTO = ['home', 'incoming', 'agent_card', 'item_needs_you', 'inbox_empty', 'done'] as const

const pageOf = (screen: (typeof PREVIEW_SCREENS)[number], lang: Lang) => {
  setLang(lang)
  const s = previewEvents(screen, now).reduce(
    (st, e) => reduce(st, e).state,
    initialState(previewStart(screen)),
  )
  setLang(lang)
  return pageFor(s)
}

afterEach(() => setLang(config.lang))

describe.each(['en', 'ru'] as const)('grid of the prototype screens (%s)', (lang) => {
  it.each(PROTO)(
    '%s: padding 4, text columns, body rows on the 27 px step, three zones',
    (screen) => {
      const p = pageOf(screen, lang)
      const glyphs = (p.images ?? []).some((i) => i.glyph !== undefined && i.y > ZONE.head.h)
      for (const c of p.containers) {
        const at = `${screen}/${c.name}`
        // рамка меню: 1 + 3, остальные 4 — текст всегда на 4 px правее x контейнера
        expect(c.padding + (c.borderWidth ?? 0), at).toBe(GRID.pad)
        const body = !['hdr', 'time', 'cnt', 'hint', 'toast', 'sel', 'rest'].includes(c.name)
        if (c.name === 'hdr') {
          expect([c.y, c.h], at).toEqual([GRID.head.y, GRID.head.h])
          expect(c.y + c.h, at).toBeLessThanOrEqual(ZONE.head.h)
        } else if (
          c.name === 'hint' ||
          c.name === 'toast' ||
          c.name === 'sel' ||
          c.name === 'rest'
        ) {
          expect([c.y, c.h], at).toEqual([GRID.foot.y, GRID.foot.h])
          expect(c.y + c.h, at).toBeLessThanOrEqual(ZONE.foot.y + ZONE.foot.h)
        } else if (body) {
          expect((c.y - GRID.bodyY) % GRID.step, `${at} y`).toBe(0)
          expect((c.h - 2 * GRID.pad) % GRID.step, `${at} h`).toBe(0)
          expect(c.y, at).toBeGreaterThanOrEqual(ZONE.body.y)
          expect(c.y + c.h, at).toBeLessThanOrEqual(ZONE.body.y + ZONE.body.h)
          if (!/^t\d$/.test(c.name)) {
            const lines = [COLS.full.x, COLS.side.x]
            expect(
              glyphs ? [...lines, ...lines.map((x) => x + GRID.glyphShift)] : lines,
              at,
            ).toContain(c.x)
            expect(c.x + c.w, at).toBeLessThanOrEqual(COLS.side.x + COLS.side.w)
          }
        }
        if (c.name === 'sel') expect(c.x, at).toBe(COLS.full.x)
      }
      // тексты начинаются на одной из двух линий (плитки главного — колонки по 138 от x=12)
      for (const c of p.containers.filter((x) => /^t\d$/.test(x.name)))
        expect((c.x - COLS.full.x) % 138, c.name).toBe(0)
    },
  )

  it('the header says «Helmi», not «HELMI»', () => {
    const hdr = pageOf('home', lang).containers.find((c) => c.name === 'hdr')?.content
    expect(hdr).toBe(copy.idle.header(false))
    expect(hdr).toBe('Helmi')
  })

  it('the bottom is a menu or a hint, never both', () => {
    for (const screen of PROTO) {
      const names = pageOf(screen, lang).containers.map((c) => c.name)
      const menu = names.includes('sel')
      const hint = names.includes('hint') || names.includes('toast')
      expect(menu && hint, screen).toBe(false)
    }
  })
})

describe('no coordinates outside the layout (design-system §5)', () => {
  // Экраны, ещё не переведённые на шаблоны (или переведённые частично: карточка без меню, суфлёр, компактный список).
  const PENDING = ['newagent', 'remembered', 'more', 'people', 'card', 'agent', 'item'].map(
    (n) => n + '.ts',
  )
  const dir = new URL('./', import.meta.url)
  const files = Object.keys(import.meta.glob('./*.ts', { eager: false, query: '?raw' }))
    .map((f) => f.slice(2))
    .filter(
      (f) =>
        !f.endsWith('.test.ts') && !['layout.ts', 'page.ts'].includes(f) && !PENDING.includes(f),
    )

  it('has screen files', () => expect(files.length).toBeGreaterThan(8))
  it.each(files)('%s: no x/y/w/h number literals', (f) => {
    const src = readFileSync(new URL(f, dir), 'utf8')
    expect([...src.matchAll(/\b(?:x|y|w|h)\s*:\s*-?\d/g)].map((m) => m[0])).toEqual([])
  })
})
