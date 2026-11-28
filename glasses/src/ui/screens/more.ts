import { copy } from '../../copy'
import { moreTiles, type AppState } from '../../state/machine'
import { COLS, innerPx, listPage } from './layout'
import type { PageSpec } from './page'

/** Строк списка «Ещё N» на экране (по одной на агента, шаг сетки 27 px: до 7). */
export const MORE_ROWS = 6

/** «Ещё N» → остальные агенты списком текстом (F5-3): шапка и часы по сетке, весь список — один контейнер, он ловит ввод. */
export function moreScreen(s: AppState): PageSpec {
  const all = moreTiles(s)
  const start = Math.max(0, Math.min(s.moreIndex - (MORE_ROWS - 1), all.length - MORE_ROWS))
  const rows = all
    .slice(start, start + MORE_ROWS)
    .map((t, k) => copy.idle.tile(start + k === s.moreIndex, t.name, t.line, innerPx(COLS.full)))
  return listPage({ head: copy.idle.moreTitle, nowMs: s.nowMs }, rows, copy.idle.moreHint)
}
