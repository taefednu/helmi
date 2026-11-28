import { copy } from '../../copy'
import { peopleOf, type AppState } from '../../state/machine'
import { COMPACT_ON_SCREEN, windowStart } from './agent'
import { COLS, innerPx, listPage } from './layout'
import type { PageSpec } from './page'

/** S4 (glasses-ux-v2): Входящие по людям. Список текстом по сетке v4: шапка, до 5 отправителей по строке, подсказка. */
export function peopleScreen(s: AppState): PageSpec {
  const people = peopleOf(s)
  const at = Math.min(s.personIndex, Math.max(0, people.length - 1))
  const start = windowStart(at, people.length, COMPACT_ON_SCREEN)
  const rows =
    people.length === 0
      ? [copy.agent.empty]
      : people
          .slice(start, start + COMPACT_ON_SCREEN)
          .map((p, k) => copy.people.row(start + k === at, p.from, p.gist, innerPx(COLS.full)))
  return listPage({ head: copy.people.title, nowMs: s.nowMs }, rows, copy.people.hint, true)
}
