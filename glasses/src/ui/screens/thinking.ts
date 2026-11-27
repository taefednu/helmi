import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { nameOf } from './agent'
import { brand, messagePage } from './layout'
import { bigLead } from './lead'
import { join, type PageSpec } from './page'

const STEPS_SHOWN = 3

/**
 * S9 (v4): главная фраза крупно картинкой — «Думаю…» или у агента «Готовлю …» с его именем в шапке; шаги и «Всё ещё»
 * текстом (меняются часто, картинка не пересылается).
 */
export function thinkingScreen(s: AppState): PageSpec {
  const steps = join(
    ...s.steps.slice(-STEPS_SHOWN).map(copy.thinking.step),
    s.slow && copy.thinking.still,
  )
  if (s.actingItem === null) {
    const lead = bigLead(copy.thinking.title, 48)
    return messagePage(
      { head: brand(), nowMs: s.nowMs },
      { ...(lead ? { lead } : { title: copy.thinking.title }), lines: steps },
    )
  }
  const what = s.items.find((i) => i.id === s.actingItem)?.title ?? nameOf(s)
  const title = copy.thinking.working(what)
  const lead = bigLead(title, 36, { minPx: 24, maxLines: 2 })
  return messagePage(
    { head: nameOf(s), nowMs: s.nowMs },
    { ...(lead ? { lead } : { title }), lines: steps },
  )
}
