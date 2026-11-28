import { describe, expect, it } from 'vitest'
import { setLang } from '../copy'
import { seedAgents } from '../mocks/seed'
import { textPx } from './budget'
import { marqueeWindow } from './marquee'

const T = { marqueePauseMs: 1500, marqueeStepMs: 250, marqueeLoops: 2 }
const W = 126 // колонка 134 − 2·padding
const LONG = 'Alina ответила — нужно твоё ок'

describe('marqueeWindow', () => {
  it('fits → the text itself, always', () => {
    for (const t of [0, 1700, 99_999]) expect(marqueeWindow('Sam ждёт', W, t, T)).toBe('Sam ждёт')
  })

  it('pause at the start, one character per step, pause at the end, then again', () => {
    expect(textPx(LONG)).toBeGreaterThan(W)
    const at = (t: number) => marqueeWindow(LONG, W, t, T)
    expect(at(0)).toBe(at(1499))
    expect(LONG.startsWith(at(0))).toBe(true)
    expect(at(1500 + 250)).toBe(LONG.slice(1).slice(0, at(1500 + 250).length))
    let last = 0
    while (textPx(LONG.slice(last)) > W) last++
    const end = LONG.slice(last)
    expect(at(1500 + 250 * last)).toBe(end) // сдвиг дошёл до конца и стоит
    expect(at(1500 + 250 * (last + 5))).toBe(end)
    expect(at(0)).not.toBe(end)
    // цикл замкнулся
    const period = 2 * 1500 + last * 250
    expect(at(period)).toBe(at(0))
    expect(at(period - 1)).toBe(end)
    // после marqueeLoops проходов строка стоит в начале: экран затихает, BLE молчит
    expect(at(2 * period - 1)).toBe(end)
    for (const t of [2 * period, 2 * period + 1500 + 250 * last, 10 * period])
      expect(at(t)).toBe(at(0))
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
