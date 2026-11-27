import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { brand, messagePage } from './layout'
import { bigLead } from './lead'
import type { PageSpec } from './page'

/** Громкость RMS/32768: речь ≈ 0.02–0.15, линейно полоска не двигается. Кривая sqrt(level·GAIN): речь → ~40–90 %, ≥ 1/GAIN → полная. */
export const LEVEL_GAIN = 4

/** Столбики уровня: 1..5 по громкости, тишина = один. */
export const levelBar = (level: number): string => {
  const cells = copy.listening.level.length
  const perceived = Math.min(1, Math.sqrt(Math.max(0, level) * LEVEL_GAIN))
  const n = Math.min(cells, Math.max(1, Math.ceil(perceived * cells)))
  return copy.listening.level.slice(0, n).join('')
}

export function listeningScreen(s: AppState): PageSpec {
  const release = s.listening?.via === 'menu' ? copy.listening.tapToSend : copy.listening.release
  // Голос с главного = «какой агент нужен» (S11'), подсказка вместо общего заголовка.
  const title = s.listening?.context === 'home' ? copy.listening.newAgent : copy.listening.title
  // v4: фраза крупно картинкой (одна на показ), уровень голоса — текстом (обновляется на каждый кадр микрофона).
  const lead = bigLead(title, 48, { minPx: 32, maxLines: 2 })
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    { ...(lead ? { lead } : { title }), lines: levelBar(s.level), hint: release },
  )
}
