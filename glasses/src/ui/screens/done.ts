import { copy } from '../../copy'
import { lines } from '../../lib/budget'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

const SUMMARY_LINES = 3
const SUMMARY_LINE = 48

export function doneScreen(s: AppState): PageSpec {
  return mainPage(
    join(copy.done.title, lines(s.doneSummary.join('\n'), SUMMARY_LINES, SUMMARY_LINE)),
  )
}
