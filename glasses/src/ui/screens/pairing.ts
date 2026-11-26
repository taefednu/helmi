import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

export function pairingScreen(s: AppState): PageSpec {
  const { code } = s.pairing
  // INV-10d: до сопряжения — просьба и код, больше ничего (адрес не показываем).
  return mainPage(
    join(copy.pairing.ask, '', code === null ? copy.pairing.waiting : copy.pairing.code(code)),
  )
}
