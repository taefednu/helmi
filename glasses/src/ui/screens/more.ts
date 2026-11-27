import { copy } from '../../copy'
import { moreTiles, type AppState } from '../../state/machine'
import { TONE, join, rule, type PageSpec } from './page'

/** Строк списка «Ещё N» на экране (по одной на агента, ≈ 30 px). */
export const MORE_ROWS = 6

/** «Ещё N» → остальные агенты списком (F5-3): без иконок, один контейнер ловит ввод. */
export function moreScreen(s: AppState): PageSpec {
  const all = moreTiles(s)
  const start = Math.max(0, Math.min(s.moreIndex - (MORE_ROWS - 1), all.length - MORE_ROWS))
  const rows = all
    .slice(start, start + MORE_ROWS)
    .map((t, k) => copy.idle.tile(start + k === s.moreIndex, t.name, t.line))
  const box = { x: 0, w: 576, padding: 4 } as const
  return {
    menu: false,
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        y: 0,
        h: 36,
        content: copy.idle.moreTitle,
        capture: false,
        brightness: TONE.head,
      },
      rule(4, 36),
      {
        ...box,
        id: 2,
        name: 'list',
        y: 68,
        h: 176,
        content: join(...rows),
        capture: true,
        brightness: TONE.draft,
      },
      {
        ...box,
        id: 3,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.idle.moreHint,
        capture: false,
        brightness: TONE.hint,
      },
    ],
  }
}
