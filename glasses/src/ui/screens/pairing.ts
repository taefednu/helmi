import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import { bigLead } from './lead'
import { offlineScreen } from './offline'
import type { PageSpec } from './page'

/**
 * S20 (v4): код — крупная цифра 56 картинкой (кадр меняется только с новым кодом); «Жду код…» и просьба текстом.
 * INV-10d: до сопряжения — просьба и код, адрес не показываем.
 */
export function pairingScreen(s: AppState): PageSpec {
  const { code, offline } = s.pairing
  if (offline) return offlineScreen(s)
  const lead = code === null ? undefined : bigLead(copy.pairing.code(code), 56, { minPx: 36 })
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    {
      ...(lead
        ? { lead }
        : { title: code === null ? copy.pairing.waiting : copy.pairing.code(code) }),
      lines: copy.pairing.ask,
    },
  )
}
