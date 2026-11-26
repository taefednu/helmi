import { describe, expect, it } from 'vitest'
import { copy } from '../copy'
import { chunkText, fit, lines } from './budget'

const seg = new Intl.Segmenter()
const len = (s: string) => Array.from(seg.segment(s)).length

const corpus: string[] = [
  '',
  '   ',
  '\n\t\r ',
  'a',
  'Hello, world',
  'x'.repeat(10_000),
  'Привет, как дела? Давай встретимся завтра в три.',
  'Oʻzbekiston gʻoyat chiroyli, bugun oʻqish gʻalaba',
  'שלום עולם, מה שלומך היום',
  'مرحبا بالعالم كيف حالك اليوم',
  '👍🏽👨‍👩‍👧‍👦🇺🇿🏳️‍🌈'.repeat(20),
  'é'.repeat(50),
  'Z͢͠͡'.repeat(30),
  'a\nb\tc\u0000d\u0007e‏f',
  'tail \uD83D',
  '\uDE00 head',
  '😀'.repeat(500),
  'a b  c\n\n\nd'.repeat(100),
  '…',
  '✓ ✕ ʻ',
]
// Детерминированная псевдослучайная смесь
let seed = 12345
const rnd = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32
const alphabet = ['a', 'Я', 'ʻ', '😀', '👨‍👩‍👧', 'é', ' ', '\n', '\t', 'ع', '\uD83D', '\u0000', '…']
for (let i = 0; i < 300; i++) {
  let s = ''
  for (let j = Math.floor(rnd() * 200); j > 0; j--)
    s += alphabet[Math.floor(rnd() * alphabet.length)]
  corpus.push(s)
}

const loneSurrogate = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/

describe('fit', () => {
  it('stays within budget, well-formed, idempotent', () => {
    for (const s of corpus) {
      for (const n of [1, 2, 8, 16, 24, 40, 90, 140, 400]) {
        const r = fit(s, n)
        expect(len(r), JSON.stringify(s)).toBeLessThanOrEqual(n)
        expect(loneSurrogate.test(r)).toBe(false)
        expect(fit(r, n)).toBe(r)
        expect(r).not.toMatch(/[\p{Cc}ʻ]/u)
      }
    }
  })

  it('handles degenerate budgets and short text', () => {
    expect(fit('abc', 0)).toBe('')
    expect(fit('abc', -3)).toBe('')
    expect(fit('', 5)).toBe('')
    expect(fit('  \n ', 5)).toBe('')
    expect(fit('abc', 3)).toBe('abc')
  })

  it('counts the ellipsis in the budget', () => {
    expect(fit('abcdef', 4)).toBe('abc…')
    expect(fit('abcdef', 1)).toBe('…')
  })

  it('never splits a grapheme', () => {
    expect(fit('Z͢͠͡Z͢͠͡Z͢͠͡', 2)).toBe('Z͢͠͡…')
    expect(fit('ééé', 2)).toBe('é…')
  })

  it('normalizes whitespace, controls and ʻ', () => {
    expect(fit('a\n\tb  c', 10)).toBe('a b c')
    expect(fit('Oʻzbek', 10)).toBe("O'zbek")
  })
})

describe('emoji and missing glyphs', () => {
  const emoji = copy.common.emojiOnly
  const pict =
    /[\p{Extended_Pictographic}\p{Regional_Indicator}\p{Emoji_Modifier}✓✕]|\u200D|\uFE0F|\u20E3/u

  it('emoji-only input becomes the emojiOnly token', () => {
    for (const s of ['🔥🔥🙌', '👨‍👩‍👧‍👦', '🇺🇿', '🇺🇿🇯🇵', '1️⃣', '👍🏽', '✓✕', ' 🙌 \n🔥 ', '🏳️‍🌈'])
      expect(fit(s, 90), s).toBe(emoji)
  })

  it('strips emoji from mixed text and collapses spaces', () => {
    expect(fit('Sent only emoji: 🔥🔥🙌', 90)).toBe('Sent only emoji:')
    expect(fit('ok 👍🏽 see you 👨‍👩‍👧‍👦 at 🇺🇿 5 1️⃣ ✓done✕', 90)).toBe('ok see you at 5 done')
    expect(fit('a🔥b', 90)).toBe('ab')
    expect(fit('Oʻzbek ʻ🔥', 90)).toBe("O'zbek '")
  })

  it('keeps our own glyphs and plain text', () => {
    expect(fit('▶ ● ○ ━ ▁▂▃▅▆ · … Привет عالم', 90)).toBe('▶ ● ○ ━ ▁▂▃▅▆ · … Привет عالم')
  })

  it('whitespace/control-only input stays empty, not the token', () => {
    expect(fit('\u0000 \n', 9)).toBe('')
  })

  it('lines handles emoji per line', () => {
    expect(lines('hi 🔥\n🙌\nx', 3, 20)).toBe(`hi\n${emoji}\nx`)
  })

  it('no emoji survive on the whole corpus', () => {
    for (const s of corpus) expect(fit(s, 400)).not.toMatch(pict)
  })
})

describe('lines', () => {
  it('limits line count and width', () => {
    expect(lines('one\n\ntwo\nthree', 2, 10)).toBe('one\ntwo')
    expect(lines('abcdefgh\nxy', 3, 4)).toBe('abc…\nxy')
    expect(lines('', 3, 4)).toBe('')
  })
})

describe('chunkText', () => {
  const text = Array.from(
    { length: 30 },
    (_, i) => `Предложение номер ${i + 1} про наш питч.`,
  ).join(' ')
  it('keeps every chunk within the limit, joins back to the text, ends on a sentence', () => {
    const parts = chunkText(text, 100)
    expect(parts.length).toBeGreaterThan(5)
    for (const p of parts)
      expect(Array.from(seg.segment(p.trimEnd())).length).toBeLessThanOrEqual(100)
    expect(parts.join('')).toBe(text)
    for (const p of parts.slice(0, -1)) expect(p.trimEnd().endsWith('.')).toBe(true)
  })
  it('never splits a word when there is no sentence end', () => {
    const words = Array.from({ length: 80 }, (_, i) => `слово${i}`).join(' ')
    const parts = chunkText(words, 50)
    expect(parts.join('')).toBe(words)
    const all = new Set(words.split(' '))
    for (const p of parts) for (const w of p.trim().split(' ')) expect(all.has(w)).toBe(true)
  })
  it('short and empty text', () => {
    expect(chunkText('Привет.')).toEqual(['Привет.'])
    expect(chunkText('')).toEqual([''])
  })
})
