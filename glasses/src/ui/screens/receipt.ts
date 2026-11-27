import { copy } from '../../copy'
import { RECEIPT_LINES, receiptPages, type AppState } from '../../state/machine'
import { iconOf, nameOf } from './agent'
import { showPage } from '../reply'
import { TONE, glyphLead } from './page'
import type { PageSpec } from './page'

/** S8: чек «что ушло» — кому, когда, прочитано ли и полный текст (листается свайпом). */
export function receiptScreen(s: AppState): PageSpec {
  // Имя агента в шапке — из словаря текущего языка, а не с плитки (там язык сервера/seed).
  // Читаем при каждом вызове: язык меняется в рантайме (F21-1).
  const copyNames: Record<string, string> = copy.agent.names
  const r = s.receipt
  const data = r?.data ?? null
  const pages = receiptPages(s)
  const at = Math.min(s.receiptPage, pages.length - 1)
  const sent = glyphLead(40, 'check', { x: 4, y: 48 }, 'dim')
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const body =
    data !== null
      ? showPage(pages[at] ?? '')
      : r?.status === 'missing'
        ? copy.receipt.missing
        : copy.receipt.loading
  return {
    menu: false,
    images: [
      { id: 1, name: 'icon', x: 4, y: 8, w: 20, h: 20, icon: iconOf(s), tone: 'dim' },
      ...(data ? sent.images : []),
    ],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        x: 28,
        w: 548,
        y: 0,
        h: 36,
        content: copy.receipt.header(copyNames[s.agentId ?? ''] ?? nameOf(s)),
        brightness: TONE.head,
      },
      {
        ...box,
        id: 3,
        name: 'who',
        x: sent.shift,
        w: 576 - sent.shift,
        y: 40,
        h: 36,
        content: data
          ? sent.lead + copy.receipt.who(data.target, copy.idle.clock(new Date(data.at)), data.read)
          : '',
        brightness: TONE.body,
      },
      // RECEIPT_LINES строк по ~27 px: 6 × 27 = 162 + поля влезают в 174
      {
        ...box,
        id: 4,
        name: 'text',
        y: 78,
        h: RECEIPT_LINES * 29,
        content: body,
        brightness: TONE.draft,
      },
      {
        ...box,
        id: 5,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.receipt.hint(pages.length > 1),
        capture: true,
        brightness: TONE.hint,
      },
    ],
  }
}
