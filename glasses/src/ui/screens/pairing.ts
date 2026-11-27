import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import type { PageSpec } from './page'

/** S20 (шаблон D): код — главное, заголовком (4); просьба ниже. INV-10d: до сопряжения — просьба и код, адрес не показываем. */
export function pairingScreen(s: AppState): PageSpec {
  const { code } = s.pairing
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    {
      title: code === null ? copy.pairing.waiting : copy.pairing.code(code),
      lines: copy.pairing.ask,
    },
  )
}
