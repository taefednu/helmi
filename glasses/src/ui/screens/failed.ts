import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { bigPhrase, brand, messagePage } from './layout'
import { join, type PageSpec } from './page'

export function failedScreen(s: AppState): PageSpec {
  const lead = bigPhrase(copy.failed.title)
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    {
      ...(lead ? { lead } : { title: copy.failed.title }),
      lines: join(
        copy.failed.reason(s.failureText) || copy.failed.unknown,
        s.retryId !== null && copy.failed.retry,
        s.retryId !== null && copy.failed.retryHint,
      ),
      // С повтором подсказка уже в строках; без него — как уйти (двойной тап → главный).
      ...(s.retryId === null && { hint: copy.done.hint }),
    },
  )
}
