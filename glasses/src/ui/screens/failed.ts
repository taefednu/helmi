import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import { join, type PageSpec } from './page'

export function failedScreen(s: AppState): PageSpec {
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    {
      title: copy.failed.title,
      lines: join(
        copy.failed.reason(s.failureText) || copy.failed.unknown,
        s.retryId !== null && copy.failed.retry,
        s.retryId !== null && copy.failed.retryHint,
      ),
    },
  )
}
