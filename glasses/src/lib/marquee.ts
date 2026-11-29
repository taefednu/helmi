import { TIMERS } from '../config'
import { fitPx, textPx } from './budget'

/**
 * Окно бегущей строки: влезает в maxPx — строка как есть; иначе показываются целые слова, окно сдвигается на слово
 * (никаких половинок букв на краях), каждое окно держится `marqueePauseMs`; так `marqueeLoops` раз, потом строка
 * стоит в начале (меньше пересылок по BLE, экран затихает). Каждый кадр ≤ maxPx (контейнер не прокручивается).
 */
export function marqueeWindow(
  text: string,
  maxPx: number,
  elapsedMs: number,
  {
    marqueePauseMs: pause,
    marqueeLoops: loops,
  }: { marqueePauseMs: number; marqueeLoops: number } = TIMERS,
): string {
  if (textPx(text) <= maxPx) return text
  const words = text.split(' ').filter((w) => w !== '')
  // Окно с i-го слова: сколько целых слов влезает; первое слово шире окна — режем по символам.
  const from = (i: number): string => {
    let out = ''
    for (const w of words.slice(i)) {
      const next = out === '' ? w : `${out} ${w}`
      if (textPx(next) > maxPx) break
      out = next
    }
    return out !== '' ? out : fitPx(words[i] ?? '', maxPx)
  }
  const starts: number[] = []
  for (let i = 0; i < words.length; i++) {
    starts.push(i)
    if (textPx(words.slice(i).join(' ')) <= maxPx) break // это окно уже показывает конец строки
  }
  const cycle = starts.length * pause
  if (elapsedMs >= loops * cycle) return from(0)
  return from(starts[Math.floor(Math.max(0, elapsedMs % cycle) / pause)] ?? 0)
}
