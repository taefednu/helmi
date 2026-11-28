import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { bigPhrase, brand, messagePage } from './layout'
import type { PageSpec } from './page'

export function offlineScreen(s: AppState): PageSpec {
  const lead = bigPhrase(copy.offline.title)
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    {
      ...(lead ? { lead } : { title: copy.offline.title }),
      lines: copy.offline.retrying,
      hint: copy.offline.hint,
    },
  )
}
