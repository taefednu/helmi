import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

/** Столбики уровня: 1..5 по громкости, тишина = один. */
export const levelBar = (level: number): string => {
  const n = Math.min(
    copy.listening.level.length,
    Math.max(1, Math.ceil(level * copy.listening.level.length)),
  )
  return copy.listening.level.slice(0, n).join('')
}

export function listeningScreen(s: AppState): PageSpec {
  const release = s.listening?.via === 'menu' ? copy.listening.tapToSend : copy.listening.release
  return mainPage(join(copy.listening.title, release, '', levelBar(s.level)))
}
