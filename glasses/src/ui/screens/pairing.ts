import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

export function pairingScreen(s: AppState): PageSpec {
  const { url, code } = s.pairing
  return mainPage(
    join(
      copy.pairing.title,
      '',
      url !== null && copy.pairing.open(url),
      code === null ? copy.pairing.waiting : copy.pairing.code(code),
    ),
  )
}
