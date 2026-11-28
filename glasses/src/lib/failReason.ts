import { FAIL_SIGNS } from '../api/types'
import { copy } from '../copy'

/** Сырая причина `card.failed.error` → фраза из copy; неизвестная → общая, сырой текст только в консоль. */
export function failReason(raw: string): string {
  const hit = FAIL_SIGNS.find(([, re]) => re.test(raw.trim()))
  if (hit) return copy.failed.reasons[hit[0]]
  if (raw) console.warn('card.failed: unrecognized reason', raw)
  return copy.failed.unknown
}
