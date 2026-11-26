import { copy } from '../copy'

/** Бюджеты текста очков (docs/product/glasses-ux.md §Бюджеты текста). */
export const BUDGET = {
  /** Шапка экрана (glasses-ux-v2 §2.8). */
  header: 32,
  /** Одна строка текста (glasses-ux-v2 §2.8). */
  line: 46,
  from: 24,
  gist: 90,
  proposal: 40,
  /** Причина сбоя card.failed.error (контракт: ≤ 80, две строки). */
  error: 80,
  preview: 140,
  step: 32,
  screen: 400,
  menuItem: 20,
  url: 60,
  code: 8,
} as const

const segmenter = new Intl.Segmenter()
export const graphemes = (s: string): string[] => Array.from(segmenter.segment(s), (x) => x.segment)

// Эмодзи (с ZWJ, тонами, VS16, флагами, кейкапами, тегами) и ✓ ✕: в шрифте очков их нет, показывали бы пустую рамку.
// ▶ — наш знак в copy.ts (Extended_Pictographic, но шрифт его рисует), оставляем.
const MISSING =
  /[0-9#*]\uFE0F?\u20E3|(?!▶)\p{Extended_Pictographic}|[\p{Emoji_Modifier}\p{Regional_Indicator}\u{E0020}-\u{E007F}✓✕]|\u200D|\uFE0F|\u20E3/gu

/** Одна строка: ʻ→', одиночные суррогаты и управляющие символы→пробел, пробелы схлопнуты. */
function clean(text: string, keepNewline: boolean): string {
  return text
    .replace(/ʻ/g, "'")
    .replace(/[\p{Cc}\p{Cs}]/gu, (c) => (keepNewline && c === '\n' ? c : ' '))
    .replace(/[^\S\n]+/g, ' ')
}

/** Без эмодзи и ✓ ✕. Было что показать, а осталось пусто (одни эмодзи) → `copy.common.emojiOnly`. */
function display(text: string): string {
  const c = clean(text, false).trim()
  const r = c.replace(MISSING, '').replace(/ {2,}/g, ' ').trim()
  return r === '' && c !== '' ? copy.common.emojiOnly : r
}

/** Текст для показа целиком (с переносами): без эмодзи и ✓ ✕. Только вывод: данные карточки не меняем. */
export function renderable(text: string): string {
  const c = clean(text, true)
  const r = c.replace(MISSING, '')
  return r.trim() === '' && c.trim() !== '' ? copy.common.emojiOnly : r
}

/** Обрезать до max графем (не режет эмодзи и составные символы); `…` входит в бюджет. */
export function fit(text: string, max: number): string {
  if (max <= 0) return ''
  const g = graphemes(display(text))
  if (g.length <= max) return g.join('')
  return (
    g
      .slice(0, max - 1)
      .join('')
      .trimEnd() + '…'
  )
}

/** До maxLines непустых строк по \n, каждая ≤ perLine графем. */
export function lines(text: string, maxLines: number, perLine: number): string {
  return clean(text, true)
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l !== '')
    .slice(0, Math.max(0, maxLines))
    .map((l) => fit(l, perLine))
    .join('\n')
}
