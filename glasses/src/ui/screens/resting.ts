import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import { heroImage, join, type PageSpec } from './page'

/**
 * S21 (characters.md §4): дневной лимит. Почтальон спит (128×128 слева, тусклый), справа заголовок «Лимит исчерпан» (4)
 * и фразы (3). Крупный текст картинкой — только S11': здесь обычный текст.
 */
export function restingScreen(s: AppState): PageSpec {
  return messagePage(
    {
      head: brand(),
      nowMs: s.nowMs,
      hero: { image: heroImage('postman', 'sleep', 'dim'), label: copy.characters.postman },
    },
    { title: copy.resting.limit, lines: join(copy.resting.now, copy.resting.bot) },
  )
}
