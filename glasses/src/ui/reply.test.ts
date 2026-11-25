import { describe, expect, it } from 'vitest'
import type { Card } from '../api/types'
import {
  renderText,
  paginate,
  showPage,
  wrapLines,
  replyPages,
  REPLY_LINE,
  REPLY_LINES,
} from './reply'

const text600 = 'Привет, Amal! Да, в четверг в 15:00 удобно — Latin words too. '
  .repeat(10)
  .slice(0, 600)

describe('paginate', () => {
  it('600 chars → several pages, concatenation is byte-equal, each page fits', () => {
    const pages = paginate(text600)
    expect(pages.length).toBeGreaterThan(1)
    expect(pages.join('')).toBe(text600)
    for (const p of pages) {
      expect(wrapLines(p).length).toBeLessThanOrEqual(REPLY_LINES)
      for (const l of showPage(p).split('\n'))
        expect(Array.from(l).length).toBeLessThanOrEqual(REPLY_LINE)
    }
  })
  it('short text is one page; newlines and long words survive', () => {
    expect(paginate('Sure')).toEqual(['Sure'])
    const t = 'a\n\n\n\nb ' + 'x'.repeat(200)
    expect(paginate(t).join('')).toBe(t)
  })
  it('empty text is one empty page', () => expect(paginate('')).toEqual(['']))
})

describe('replyPages', () => {
  const card = (n: number): Card => ({
    id: 'c',
    version: 1,
    status: 'pending',
    created_at: 'x',
    source: 'incoming',
    from: 'A',
    gist: 'g',
    proposal: 'p',
    preview: text600.slice(0, n),
    actions: [
      { kind: 'tg.send_message', chat_id: '1', chat_title: 'A', text: text600.slice(0, n) },
    ],
  })
  it('single action: pages concatenate to the render string', () => {
    const c = card(600)
    expect(replyPages(c).join('')).toBe(renderText(c))
    expect(renderText(c)).toBe(text600)
  })
  it('emoji are dropped at render only; preview stays as is', () => {
    const c = { ...card(10), preview: 'Ok 👍 да\nнет' }
    expect(replyPages(c).join('')).toBe('Ok  да\nнет')
    expect(c.preview).toBe('Ok 👍 да\nнет')
  })
})
