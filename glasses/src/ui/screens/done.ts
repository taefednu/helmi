import { config } from '../../config'
import { copy, dictionaries } from '../../copy'
import type { Card } from '../../api/types'
import { BUDGET, fit, lines } from '../../lib/budget'
import type { AppState } from '../../state/machine'
import { join, mainPage, type PageSpec } from './page'

const SUMMARY_LINES = 3
const SUMMARY_LINE = 48

/**
 * Строки итога из действий карточки и словаря языка. Сервер шлёт summary по-английски
 * (`Sent to Amal`), а очки говорят на языке интерфейса. Нет карточки — summary сервера как есть.
 */
export function doneLines(
  card: Card | undefined,
  summary: string[],
  lang: 'en' | 'ru' = config.lang,
): string[] {
  const t = dictionaries[lang]
  if (!card || card.actions.length === 0) return summary
  return card.actions.slice(0, SUMMARY_LINES).map((a, i) => {
    switch (a.kind) {
      case 'tg.send_message':
      case 'tg.send_link':
        return t.done.sentTo(a.chat_title)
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
  return mainPage(join(copy.done.title, lines(text, SUMMARY_LINES, SUMMARY_LINE)))
}
