import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import { bigLead } from './lead'
import { heroImage, join, type PageSpec } from './page'

/**
 * S21 (characters.md §4): дневной лимит. Почтальон спит (128×128 слева, тусклый), справа заголовок «Лимит исчерпан»
 * крупно картинкой (v4) и фразы текстом (3).
 */
export function restingScreen(s: AppState): PageSpec {
  const lead = bigLead(copy.resting.limit, 36, { minPx: 24, maxLines: 2 })
  return messagePage(
    {
      head: brand(),
      nowMs: s.nowMs,
      hero: { image: heroImage('postman', 'sleep', 'dim'), label: copy.characters.postman },
    },
    {
      ...(lead ? { lead } : { title: copy.resting.limit }),
      lines: join(copy.resting.now, copy.resting.bot),
    },
  )
}
