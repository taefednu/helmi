import { describe, expect, it } from 'vitest'
import { fit, lines } from './budget'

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
    expect(fit('👨‍👩‍👧‍👦👨‍👩‍👧‍👦👨‍👩‍👧‍👦', 2)).toBe('👨‍👩‍👧‍👦…')
    expect(fit('ééé', 2)).toBe('é…')
  })

  it('normalizes whitespace, controls and ʻ', () => {
    expect(fit('a\n\tb  c', 10)).toBe('a b c')
    expect(fit('Oʻzbek', 10)).toBe("O'zbek")
  })
})

describe('lines', () => {
  it('limits line count and width', () => {
    expect(lines('one\n\ntwo\nthree', 2, 10)).toBe('one\ntwo')
    expect(lines('abcdefgh\nxy', 3, 4)).toBe('abc…\nxy')
    expect(lines('', 3, 4)).toBe('')
  })
})
