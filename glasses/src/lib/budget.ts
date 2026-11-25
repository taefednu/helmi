/** Бюджеты текста очков (docs/product/glasses-ux.md §Бюджеты текста). */
export const BUDGET = {
  from: 24,
  gist: 90,
  proposal: 40,
  preview: 140,
  step: 32,
  screen: 400,
  menuItem: 16,
  url: 60,
  code: 8,
} as const

const segmenter = new Intl.Segmenter()
const graphemes = (s: string): string[] => Array.from(segmenter.segment(s), (x) => x.segment)

/** Одна строка: ʻ→', одиночные суррогаты и управляющие символы→пробел, пробелы схлопнуты. */
function clean(text: string, keepNewline: boolean): string {
  return text
    .replace(/ʻ/g, "'")
    .replace(/[\p{Cc}\p{Cs}]/gu, (c) => (keepNewline && c === '\n' ? c : ' '))
    .replace(/[^\S\n]+/g, ' ')
}

/** Обрезать до max графем (не режет эмодзи и составные символы); `…` входит в бюджет. */
export function fit(text: string, max: number): string {
  if (max <= 0) return ''
  const g = graphemes(clean(text, false).trim())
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
