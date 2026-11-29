import { describe, expect, it } from 'vitest'
import { setLang } from '../copy'
import { seedAgents } from '../mocks/seed'
import { textPx } from './budget'
import { marqueeWindow } from './marquee'

const T = { marqueePauseMs: 1500, marqueeLoops: 2 }
const W = 126 // колонка 134 − 2·padding
const LONG = 'Alina ответила — нужно твоё ок'

describe('marqueeWindow', () => {
  it('fits → the text itself, always', () => {
    for (const t of [0, 1700, 99_999]) expect(marqueeWindow('Sam ждёт', W, t, T)).toBe('Sam ждёт')
  })

  it('whole words only: each window holds one pause, then moves one word; no half letters', () => {
    expect(textPx(LONG)).toBeGreaterThan(W)
    const at = (t: number) => marqueeWindow(LONG, W, t, T)
    const words = LONG.split(' ')
    expect(at(0)).toBe(at(1499))
    for (const t of [0, 1500, 3000, 4500]) {
      const w = at(t)
      expect(
        w.split(' ').every((x) => words.includes(x)),
        w,
      ).toBe(true) // только целые слова
    }
    expect(at(0)).not.toBe(at(1500))
    // последнее окно — конец строки
    const end = [0, 1, 2, 3, 4, 5, 6, 7].map((k) => at(1500 * k)).find((w) => LONG.endsWith(w))
    expect(end).toBeDefined()
    // после marqueeLoops проходов строка стоит в начале: экран затихает, BLE молчит
    expect(at(10 * 60_000)).toBe(at(0))
  })

  it('no frame is wider than the container, all mock statuses, en and ru', () => {
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      for (const a of seedAgents(new Date('2026-11-26T15:05:00+05:00')))
        for (let t = 0; t < 30_000; t += 125)
          expect(textPx(marqueeWindow(a.line, W, t, T))).toBeLessThanOrEqual(W)
    }
    setLang('en')
  })
})
