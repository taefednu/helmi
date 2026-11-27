import { describe, expect, it } from 'vitest'
import type { Card } from '../api/types'
import {
  renderText,
  paginate,
  showPage,
  wrapLines,
  replyPages,
  replyShownPages,
  msgPages,
  readAt,
  readPages,
  MSG_LINES,
  cardView,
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

describe('msgPages / readAt', () => {
  const card = (incoming: string | undefined, preview = 'Sure'): Card =>
    ({
      id: 'a',
      version: 1,
      status: 'pending',
      created_at: 'x',
      source: 'incoming',
      from: 'A',
      gist: 'the gist',
      proposal: 'p',
      preview,
      incoming,
      actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'A', text: preview }],
    }) as Card
  const lines = (n: number) => Array.from({ length: n }, (_, i) => `l${i + 1}`).join('\n')

  it('up to MSG_LINES lines: one page, whole', () => {
    expect(msgPages(card(lines(MSG_LINES)))).toEqual([lines(MSG_LINES)])
  })
  it('longer: no line is lost between pages, the last visible line is the counter', () => {
    const pages = msgPages(card(lines(10)))
    expect(pages.length).toBe(5)
    const shown = pages.flatMap((p) => p.split('\n').filter((l) => !l.startsWith('…')))
    expect(shown).toEqual(lines(10).split('\n'))
  })
  it('empty incoming counts as absent: the gist', () => {
    expect(msgPages(card(''))).toEqual(['the gist'])
  })
  it('no incoming: the gist', () => {
    expect(msgPages(card(undefined))).toEqual(['the gist'])
  })
  it('reading steps: msg pages first, then the reply pages', () => {
    const c = card(lines(10), 'x'.repeat(300))
    const m = msgPages(c).length
    const r = replyShownPages(c).length
    expect(readPages(c)).toBe(m + r - 1)
    expect(readAt(c, 0)).toEqual({ msg: 0, reply: 0 })
    expect(readAt(c, m - 1)).toEqual({ msg: m - 1, reply: 0 })
    expect(readAt(c, m)).toEqual({ msg: m - 1, reply: 1 })
  })
})

describe('cardView: sender name', () => {
  const card = (from: string, gist: string, over: Partial<Card> = {}, to = from): Card =>
    ({
      id: 'a',
      version: 1,
      status: 'pending',
      created_at: 'x',
      source: 'incoming',
      from,
      gist,
      proposal: 'p',
      preview: 'Sure',
      actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: to, text: 'Sure' }],
      ...over,
    }) as Card
  it('the gist starts with the sender: no second «Sam: »', () => {
    expect(cardView(card('Sam', 'Sam asks about the invoice')).msg).toBe(
      'Sam asks about the invoice',
    )
    expect(cardView(card('Sam', 'Sam')).msg).toBe('Sam')
  })
  it('a longer name is not the sender: Samuel keeps the prefix', () => {
    expect(cardView(card('Sam', 'Samuel asks')).msg).toBe('Sam: Samuel asks')
  })
  it('raw incoming or translation starting with the name keeps the prefix', () => {
    expect(cardView(card('Sam', 'g', { incoming: 'Sam: hi' })).msg).toBe('Sam: Sam: hi')
    expect(cardView(card('Sam', 'Sam asks', { translation: 'Sam asks' })).msg).toBe('Sam: Sam asks')
  })
  it('the gist with another recipient: the recipient stays visible', () => {
    expect(cardView(card('Sam', 'Sam asks', {}, 'Dev chat')).msg).toBe('To: Dev chat: Sam asks')
  })
  it('photo and voice marks stay visible', () => {
    expect(cardView(card('Sam', 'Sam asks', { has_photo: true, has_voice: true })).msg).toBe(
      'voice · photo: Sam asks',
    )
  })
})
