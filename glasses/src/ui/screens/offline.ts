import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import type { PageSpec } from './page'

export function offlineScreen(s: AppState): PageSpec {
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    { title: copy.offline.title, lines: copy.offline.retrying },
  )
}
