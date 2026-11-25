import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

const STEPS_SHOWN = 3

export function thinkingScreen(s: AppState): PageSpec {
  return mainPage(
    join(
      copy.thinking.title,
      ...s.steps.slice(-STEPS_SHOWN).map(copy.thinking.step),
      s.slow && copy.thinking.still,
    ),
  )
}
