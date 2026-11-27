import { TIMERS } from '../config'
import { graphemes, textPx } from './budget'

/**
 * Окно бегущей строки: влезает в maxPx — строка как есть; иначе пауза на начале, сдвиг на символ за шаг до конца,
 * пауза на конце, по кругу. Каждый кадр ≤ maxPx (контейнер не прокручивается). Кадр левый, без центровки: ширина
 * окна гуляет, и центр дёргал бы текст.
 */
export function marqueeWindow(
  text: string,
  maxPx: number,
  elapsedMs: number,
  {
    marqueePauseMs: pause,
    marqueeStepMs: step,
  }: { marqueePauseMs: number; marqueeStepMs: number } = TIMERS,
): string {
  if (textPx(text) <= maxPx) return text
  const g = graphemes(text)
  const at = (i: number): string => {
    let out = ''
    for (const ch of g.slice(i)) {
      if (textPx(out + ch) > maxPx) break
      out += ch
    }
    return out
  }
  let last = 0
  while (last < g.length - 1 && textPx(g.slice(last).join('')) > maxPx) last++
  const t = Math.max(0, elapsedMs) % (2 * pause + last * step)
  return at(t < pause ? 0 : Math.min(last, Math.floor((t - pause) / step)))
}
