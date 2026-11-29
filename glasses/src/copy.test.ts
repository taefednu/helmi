import { describe, expect, it } from 'vitest'
import { copy, dictionaries } from './copy'
import { BUDGET, fit } from './lib/budget'

const seg = new Intl.Segmenter()
const len = (s: string) => Array.from(seg.segment(s)).length
const long = (n: number) => '😀Я'.repeat(n)
const banned = /[✓✕ʻ]/

describe('pairing copy', () => {
  it('the code is shown with spaces between digits', () => {
    expect(dictionaries.ru.pairing.code('123456')).toBe('1 2 3 4 5 6')
  })
})

function strings(v: unknown): string[] {
  if (typeof v === 'string') return [v]
  if (Array.isArray(v)) return v.flatMap(strings)
  if (v && typeof v === 'object') return Object.values(v).flatMap(strings)
  return []
}

describe('copy', () => {
  it('has no glyphs missing from the glasses font', () => {
    for (const s of strings(copy)) expect(s).not.toMatch(banned)
  })

  it('every glyph of copy survives display cleaning', () => {
    for (const s of strings(copy)) expect(fit(s, 999), s).toBe(s.replace(/\s+/g, ' ').trim())
  })

  it('templates with max-length input stay in budget', () => {
    const outs = {
      meta: copy.card.meta(99, 99, long(200), '59m'),
      proposal: copy.card.proposal(long(200)),
      step: copy.thinking.step(long(200)),
      sentTo: copy.done.sentTo(long(200)),
      event: copy.done.event(long(200)),
      code: copy.pairing.code(long(200)),
      waiting: copy.idle.waiting(99999),
      footer: copy.idle.footer(99999, true, false),
    }
    for (const [k, s] of Object.entries(outs)) {
      expect(s, k).not.toMatch(banned)
      expect(len(s), k).toBeLessThan(BUDGET.screen)
    }
    expect(len(copy.thinking.step(long(200)))).toBeLessThanOrEqual(BUDGET.step)
    expect(len(copy.card.proposal(long(200)))).toBeLessThanOrEqual(BUDGET.proposal + 2)
  })

  it('menu items fit', () => {
    for (const s of Object.values(copy.menu))
      for (const t of typeof s === 'string' ? [s] : [s(true), s(false)])
        expect(len(t)).toBeLessThanOrEqual(BUDGET.menuItem)
  })

  it('every screen fits the screen budget at worst case', () => {
    const screens = [
      [
        copy.idle.header(false),
        copy.idle.waiting(99999),
        copy.idle.tapToReview,
        copy.idle.holdToCommand,
        copy.idle.footer(99999, true, true),
      ],
      [
        copy.card.meta(99, 99, long(200), '59m'),
        '😀'.repeat(BUDGET.gist),
        copy.card.proposal(long(200)),
        '😀'.repeat(BUDGET.preview),
        copy.card.hint,
      ],
      [
        copy.thinking.title,
        copy.thinking.step(long(99)),
        copy.thinking.step(long(99)),
        copy.thinking.step(long(99)),
        copy.thinking.still,
      ],
      [copy.done.title, copy.done.sentTo(long(99)), copy.done.event(long(99))],
      [copy.pairing.ask, copy.pairing.code(long(99))],
    ]
    for (const s of screens) expect(len(s.join('\n'))).toBeLessThanOrEqual(BUDGET.screen)
  })

  it('empty queue copy', () => {
    expect(copy.idle.waiting(0)).toBe('0 waiting')
  })
})

describe('card who line (live run 29.11, L8)', () => {
  it('a private chat named a bit differently from the sender gets no "To:"', () => {
    const who = dictionaries.ru.card.who
    expect(who('кристинка копанева', 'Кристинка Копанева 🌸', false, false)).not.toContain('Кому')
    expect(who('Alina', 'alina', false, false)).not.toContain('Кому')
  })
  it('a group still shows where the reply goes', () => {
    expect(dictionaries.ru.card.who('Alina', 'Работа: дизайн', false, false)).toContain('Кому')
    expect(dictionaries.ru.card.who('Alina', 'Alina team', false, false)).toContain('Кому')
  })
})
