import { copy } from '../../copy'
import { receiptPages, type AppState } from '../../state/machine'
import { nameOf } from './agent'
import { showPage } from '../reply'
import { bigPhrase, messagePage } from './layout'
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
  const body =
    data !== null
      ? showPage(pages[at] ?? '')
      : r?.status === 'missing'
        ? copy.receipt.missing
        : copy.receipt.loading
  // «Чека нет» — главная фраза, не меняется: крупно. С данными главное — кому/когда/прочитано: длинное, с глифом — текстом.
  const lead =
    r?.status === 'missing' && data === null ? bigPhrase(copy.receipt.missing) : undefined
  return messagePage(
    { head: copy.receipt.header(copyNames[s.agentId ?? ''] ?? nameOf(s)), nowMs: s.nowMs },
    {
      ...(lead
        ? { lead }
        : {
            title: data
              ? copy.receipt.who(data.target, copy.idle.clock(new Date(data.at)), data.read)
              : '',
            glyph: data ? ('check' as const) : undefined,
            lines: body,
          }),
      hint: copy.receipt.hint(pages.length > 1),
    },
  )
}
