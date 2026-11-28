import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { setLang } from '../../copy'
import { textPx } from '../../lib/budget'
import { seedReceipts } from '../../mocks/seed'
import { initialState, type AppState } from '../../state/machine'
import { overflows } from '../fit'
import { COLS, innerPx } from './layout'
import { receiptScreen } from './receipt'

const NOW = new Date('2026-11-26T15:05:00+05:00')

afterEach(() => setLang(config.lang))

describe('S8 receipt text wraps like the box does', () => {
  it.each(['en', 'ru'] as const)(
    '%s: every line fits the column and is as full as it can be',
    (lang) => {
      setLang(lang)
      const s: AppState = {
        ...initialState('idle'),
        nowMs: NOW.getTime(),
        screen: 'receipt',
        receipt: { id: 'r', status: 'ready', data: seedReceipts(NOW)[0] ?? null },
      }
      const box = receiptScreen(s).containers.find((c) => c.name === 'lines')
      const lines = (box?.content ?? '').split('\n')
      const w = innerPx(COLS.full)
      expect(lines.length).toBeGreaterThan(1)
      lines.forEach((l, i) => {
        expect(textPx(l), l).toBeLessThanOrEqual(w)
        // жадный перенос: первое слово следующей строки сюда не влезло бы
        const next = (lines[i + 1] ?? '').split(' ')[0]
        if (next) expect(textPx(`${l} ${next}`), `${l} | ${next}`).toBeGreaterThan(w)
      })
      expect(box && overflows(box)).toBe(false)
    },
  )
})
