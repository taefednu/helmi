import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

export function failedScreen(s: AppState): PageSpec {
  return mainPage(
    join(
      copy.failed.title,
      copy.failed.reason(s.failureText) || copy.failed.unknown,
      s.retryId !== null && copy.failed.retry,
      s.retryId !== null && copy.failed.retryHint,
    ),
  )
}
