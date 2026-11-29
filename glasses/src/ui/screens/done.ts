import { copy, dictOf, getLang, type Lang } from '../../copy'
import type { Card } from '../../api/types'
import { bigTextSupported } from '../../lib/bigtext'
import { BUDGET, fit, lines } from '../../lib/budget'
import type { AppState } from '../../state/machine'
import { TONE } from './page'
import { brand, messagePage } from './layout'
import type { PageSpec } from './page'

const SUMMARY_LINES = 3
const SUMMARY_LINE = 48

/**
 * Строки итога из действий карточки и словаря языка. Сервер шлёт summary по-английски
 * (`Sent to Sam`), а очки говорят на языке интерфейса. Нет карточки — summary сервера как есть.
 */
export function doneLines(
  card: Card | undefined,
  summary: string[],
  lang: Lang = getLang(),
): string[] {
  const t = dictOf(lang)
  if (!card || card.actions.length === 0) return summary
  return card.actions.slice(0, SUMMARY_LINES).map((a, i) => {
    switch (a.kind) {
      case 'tg.send_message':
      case 'tg.send_link':
        return t.done.sentTo(a.chat_title)
      case 'gmail.send':
        return t.done.sentTo(a.to_email)
      case 'cal.create_event': {
        const d = new Date(a.start)
        if (Number.isNaN(d.getTime())) return summary[i] ?? fit(a.title, BUDGET.step)
        const day = d.toLocaleDateString(lang, { weekday: 'short' })
        return t.done.event(t.done.when(day, t.idle.clock(d)))
      }
      case 'reminder.create':
        return summary[i] ?? fit(a.text, BUDGET.step)
    }
  })
}

export function doneScreen(s: AppState): PageSpec {
  const card = s.queue.find((c) => c.id === s.doneCardId)
  const text = doneLines(card, s.doneSummary).join('\n')
  // v4 (refs/v4/done.png): «✓ Готово» крупно-жирно одной картинкой (не зависит от данных: кадр строится один раз);
  // без canvas — обычная строка с глифом-галочкой.
  const lead = bigTextSupported()
    ? {
        name: 'title',
        content: copy.done.title,
        tone: TONE.body,
        rows: 3,
        big: { px: 48, minPx: 32, maxLines: 1, check: true },
      }
    : undefined
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    {
      ...(lead ? { lead } : { title: copy.done.title, glyph: 'check' as const }),
      lines: lines(text, SUMMARY_LINES, SUMMARY_LINE),
      hint: copy.done.hint,
    },
  )
}
