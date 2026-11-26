import type { AgentDraft } from '../../api/types'
import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { BUDGET, fitWords, graphemes } from '../../lib/budget'
import { wrapLines } from '../reply'
import { join, type PageSpec } from './page'

type Assumed = AgentDraft['assumed'][number]

/** Какие поля анкеты стоят за какой строкой «Понял так»: любое додуманное → пометка у строки. */
const BEHIND: Record<keyof AgentDraft['understood'], Assumed[]> = {
  where: ['scope', 'triggers'],
  does: ['instruction', 'allowed_actions', 'icon_key'],
  calls: ['when_to_call', 'display_mode'],
}

/** Строк экрана на одну строку пересказа: 3 × 2 = 6 строк в теле 176 px (≈ 27 px на строку). */
const ROW_LINES = 2

/** Строка пересказа: переносится по словам на ≤ ROW_LINES строк по BUDGET.line; не влезло — режем по слову с «…», пометка остаётся. */
function row(text: string, mark: string): string {
  const wrap = (t: string): string[] => wrapLines(t + mark).map((l) => l.trimEnd())
  let max = BUDGET.line * ROW_LINES - graphemes(mark).length
  let out = wrap(text)
  while (out.length > ROW_LINES && max > 1) out = wrap(fitWords(text, max--))
  return out.join('\n')
}

/** S11: «Новый агент · «имя»», «Понял так:», три строки (додуманное с пометкой), подсказка. */
export function newAgentScreen(s: AppState): PageSpec {
  const d = s.draft
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const rows = (['where', 'does', 'calls'] as const).map((k) =>
    row(
      d?.understood[k] ?? '',
      BEHIND[k].some((a) => d?.assumed.includes(a) === true) ? copy.newAgent.assumed : '',
    ),
  )
  return {
    menu: false,
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        y: 0,
        h: 36,
        content: copy.newAgent.header(d?.spec.name ?? ''),
        brightness: 2,
      },
      {
        ...box,
        id: 2,
        name: 'lead',
        y: 40,
        h: 32,
        padding: 1, // строка ≈ 27 px: при padding 4 в 32 px рисуется полоса прокрутки
        content: copy.newAgent.understood,
        brightness: 4,
      },
      { ...box, id: 3, name: 'body', y: 72, h: 176, content: join(...rows), brightness: 3 },
      {
        ...box,
        id: 4,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.newAgent.hint,
        capture: true,
        brightness: 1,
      },
    ],
  }
}
