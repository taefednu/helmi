import { afterEach, describe, expect, it } from 'vitest'
import { PREVIEW_SCREENS, config } from '../config'
import { setLang, type Lang } from '../copy'
import { previewEvents, previewStart } from '../mocks/preview'
import type { AppEvent } from '../state/events'
import { initialState, reduce, type AppState } from '../state/machine'
import { fitContainer, fitPage, overflows } from './fit'
import { pageFor, type ContainerSpec } from './screens'

const now = new Date('2026-11-26T10:05:00Z')
const g = (gesture: 'tap' | 'double_tap' | 'swipe_down' | 'swipe_up'): AppEvent => ({
  kind: 'gesture',
  gesture,
})
const down = (n: number): AppEvent[] => Array.from({ length: n }, () => g('swipe_down'))

/** Пути жестами от экрана превью: меню S2' по всем пунктам, листание карточек, списков и меню S7. */
const PATHS: AppEvent[][] = [
  [],
  [g('double_tap')],
  [g('double_tap'), ...down(1)],
  [g('double_tap'), ...down(2)],
  [g('double_tap'), ...down(3)],
  down(1),
  down(2),
  down(4),
  [g('swipe_up')],
]

/** Все состояния матрицы: экран превью × путь жестов; язык ставится до событий (сид и плитки на нём). */
function states(lang: Lang): [string, AppState][] {
  const out: [string, AppState][] = []
  for (const screen of PREVIEW_SCREENS)
    for (const [k, path] of PATHS.entries()) {
      setLang(lang)
      const s = [...previewEvents(screen, now), ...path].reduce(
        (st, e) => reduce(st, e).state,
        initialState(previewStart(screen)),
      )
      setLang(lang) // lang_* меняют язык по дороге
      out.push([`${screen}#${k}`, s])
    }
  return out
}

const where = (name: string, c: ContainerSpec): string =>
  `${name} ${c.name} ${c.w}x${c.h}: ${c.content.replace(/\n/g, '⏎')}`

afterEach(() => setLang(config.lang))

describe('no container scrolls (P0 27.11: ru overflow turned swipes into scrolling)', () => {
  it.each(['en', 'ru'] as const)('%s: every screen fits by layout, before the guard', (lang) => {
    const bad = states(lang).flatMap(([name, s]) =>
      pageFor(s)
        .containers.filter(overflows)
        .map((c) => where(name, c)),
    )
    expect(bad).toEqual([])
  })

  it('xx (+40 %): the guard leaves nothing that would scroll', () => {
    const bad = states('xx').flatMap(([name, s]) =>
      fitPage(pageFor(s))
        .containers.filter(overflows)
        .map((c) => where(name, c)),
    )
    expect(bad).toEqual([])
  })
})

describe('pictures on every preview page', () => {
  const hit = (
    a: { x: number; y: number; w: number; h: number },
    b: { x: number; y: number; w: number; h: number },
  ): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

  it.each(['en', 'ru'] as const)('%s: <= 4 images, unique ids, no picture over a text', (lang) => {
    const bad = states(lang).flatMap(([name, s]) => {
      const p = pageFor(s)
      const imgs = p.images ?? []
      const ids = [...p.containers.map((c) => c.id), ...imgs.map((i) => i.id)]
      const over = p.containers
        // S11'-img: тайлы общего кадра лежат под меню найма намеренно, низ кадра (y >= 224) чёрный (frame.test.ts).
        .filter((c) => c.content.trim() !== '' && imgs.some((i) => !i.frame && hit(c, i)))
        .map((c) => `${name} ${c.name} under a picture`)
      return [
        ...(imgs.length > 4 ? [`${name}: ${imgs.length} images`] : []),
        ...(new Set(ids).size !== ids.length ? [`${name}: duplicate ids`] : []),
        ...over,
      ]
    })
    expect(bad).toEqual([])
  })
})

describe('fitContainer', () => {
  const tile: ContainerSpec = {
    id: 7,
    name: 't1',
    x: 0,
    y: 140,
    w: 138,
    h: 112,
    content: '▶ Входящие\n1 письмо тебе от Амаля\n3 скрыто',
    capture: false,
    brightness: 2,
    padding: 4,
  }

  it('cuts the wrapped row with «…» and keeps the last explicit row', () => {
    expect(overflows(tile)).toBe(true)
    const f = fitContainer(tile)
    expect(overflows(f)).toBe(false)
    const rows = f.content.split('\n')
    expect(rows[0]).toBe('▶ Входящие')
    expect(rows.at(-1)).toBe('3 скрыто')
    expect(rows[1]).toMatch(/…$/)
  })

  it('leaves fitting text untouched', () => {
    const ok = { ...tile, content: '▶ Входящие\n3 скрыто' }
    expect(fitContainer(ok)).toBe(ok)
  })

  it('one-line box: a long line is cut to one line', () => {
    const one = {
      ...tile,
      w: 408,
      h: 30,
      padding: 1,
      content: 'Тап — открыть · Удерживай — сказать агенту',
    }
    const f = fitContainer(one)
    expect(overflows(f)).toBe(false)
    expect(f.content).toMatch(/…$/)
  })
})
