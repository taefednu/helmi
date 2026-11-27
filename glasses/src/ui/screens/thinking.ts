import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { nameOf } from './agent'
import { brand, messagePage } from './layout'
import { join, type PageSpec } from './page'

const STEPS_SHOWN = 3

/** S9 (шаблон D): у агента — метка с его именем и заголовок «Готовлю …» (4); без агента — «Думаю…»; ниже шаги (3). */
export function thinkingScreen(s: AppState): PageSpec {
  const steps = join(
    ...s.steps.slice(-STEPS_SHOWN).map(copy.thinking.step),
    s.slow && copy.thinking.still,
  )
  if (s.actingItem === null)
    return messagePage(
      { head: brand(), nowMs: s.nowMs },
      { title: copy.thinking.title, lines: steps },
    )
  const what = s.items.find((i) => i.id === s.actingItem)?.title ?? nameOf(s)
  return messagePage(
    { head: nameOf(s), nowMs: s.nowMs },
    { title: copy.thinking.working(what), lines: steps },
  )
}
