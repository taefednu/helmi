import { getTextWidth } from '@evenrealities/pretext'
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
  /** Кусок суфлёра S14: ≤ 7 строк по 46 в контейнере 208 px (glasses-ux-v2 S14: «до ~300»). */
  prompter: 280,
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

/** Как `fit`, но режет по границе слова (`…` входит в бюджет); слово длиннее бюджета режется как в `fit`. */
export function fitWords(text: string, max: number): string {
  const t = display(text)
  const g = graphemes(t)
  if (g.length <= max) return t
  const cut = g.slice(0, max - 1)
  const sp = cut.lastIndexOf(' ')
  return (sp > 0 ? cut.slice(0, sp) : cut).join('').trimEnd() + '…'
}

/** Ширина строки шрифтом очков, px (замер @evenrealities/pretext, как рисует прошивка). */
export const textPx = (t: string): number => getTextWidth(t)

/** Пробелы шириной с `text` (±полпробела): отступ под маркер ▶ или ★ без зигзага при пропорциональном шрифте. */
export const blankLike = (text: string): string =>
  ' '.repeat(Math.max(0, Math.round(textPx(text) / textPx(' '))))

/** Как `fitWords`, но по ширине в px: строка ≤ maxPx, режется по слову, `…` входит в ширину. */
export function fitPx(text: string, maxPx: number): string {
  const t = display(text)
  if (textPx(t) <= maxPx) return t
  const g = graphemes(t)
  let n = g.length
  while (n > 0 && textPx(g.slice(0, n).join('').trimEnd() + '…') > maxPx) n--
  const cut = g.slice(0, n)
  const sp = cut.lastIndexOf(' ')
  return (sp > 0 && n < g.length ? cut.slice(0, sp) : cut).join('').trimEnd() + '…'
}

/** Перенос по словам в maxPx: до maxLines строк, каждая ≤ maxPx; слова не режутся, «…» только у последней, если не влезло. */
export function wrapPx(text: string, maxPx: number, maxLines: number): string[] {
  const words = display(text)
    .split(' ')
    .filter((w) => w !== '')
  const out: string[] = []
  let i = 0
  while (i < words.length && out.length < maxLines) {
    let line = ''
    while (i < words.length) {
      const next = line === '' ? (words[i] ?? '') : `${line} ${words[i]}`
      if (textPx(next) > maxPx && line !== '') break
      line = next
      i++
      if (textPx(line) > maxPx) break // одно слово шире строки: его режет fitPx
    }
    out.push(line)
  }
  if (out.length > 0)
    out[out.length - 1] = fitPx(
      words.length > i
        ? `${out[out.length - 1]} ${words.slice(i).join(' ')}`
        : (out[out.length - 1] ?? ''),
      maxPx,
    )
  return out.map((l) => fitPx(l, maxPx))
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

/**
 * Кусок текста для суфлёра: до `max` графем, конец — на конце предложения, иначе на пробеле.
 * Склейка кусков = исходный текст (пробелы остаются в конце куска). Слово длиннее `max` режется.
 */
export function chunkText(text: string, max: number = BUDGET.prompter): string[] {
  const g = graphemes(text.trim())
  const out: string[] = []
  for (let i = 0; i < g.length;) {
    if (g.length - i <= max) {
      out.push(g.slice(i).join(''))
      break
    }
    const win = g.slice(i, i + max + 1) // +1: пробел сразу за окном тоже граница
    let n = 0
    for (let k = 1; k < win.length; k++)
      if (/\s/u.test(win[k] ?? '') && /[.!?…]/u.test(win[k - 1] ?? '')) n = k + 1
    if (n === 0)
      for (let k = win.length - 1; k > 0; k--)
        if (/\s/u.test(win[k] ?? '')) {
          n = k + 1
          break
        }
    if (n === 0) n = max
    out.push(g.slice(i, i + n).join(''))
    i += n
  }
  return out.length > 0 ? out : ['']
}
