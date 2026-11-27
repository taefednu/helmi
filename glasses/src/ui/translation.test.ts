import { describe, expect, it } from 'vitest'
import type { Card } from '../api/types'
import { APPROVE_GUARD_MS } from '../config'
import { copy } from '../copy'
import { initialState, reduce, type AppState } from '../state/machine'
import { pageFor } from './screens'
import {
  CARD_LINE,
  cardView,
  REPLY_LINES,
  msgPages,
  paginate,
  readPages,
  replyPages,
  replyShownPages,
  renderText,
} from './reply'

const LONG = 'Привет, давай созвонимся по пилоту в четверг после обеда. '.repeat(6).trim()
const base = (over: Partial<Card> = {}): Card => ({
  id: 'c1',
  version: 1,
  status: 'pending',
  created_at: '2026-11-26T10:00:00Z',
  source: 'incoming',
  from: 'Dina',
  gist: 'gist',
  proposal: 'proposal',
  preview: LONG,
  incoming: 'Hi, shall we talk on Thursday?',
  actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Dina', text: LONG }],
  ...over,
})
const stateOf = (c: Card): AppState => ({
  ...initialState('idle'),
  screen: 'card',
  queue: [c],
  cardId: c.id,
  index: 0,
  guardMs: APPROVE_GUARD_MS,
})
const text = (s: AppState) =>
  pageFor(s)
    .containers.map((c) => c.content)
    .join('\n')
const tap = (s: AppState) => reduce(structuredClone(s), { kind: 'gesture', gesture: 'tap' })

describe('F33 translation on S2', () => {
  it('no fields: no labels, pages identical to the original', () => {
    const c = base()
    expect(text(stateOf(c))).not.toContain(copy.card.translated.forYou)
    expect(text(stateOf(c))).not.toContain(copy.card.translated.from('en'))
    expect(replyShownPages(c)).toEqual(paginate(renderText(c), REPLY_LINES, CARD_LINE))
  })

  it('incoming translation: label with language name goes after the original', () => {
    const c = base({ translation: 'Привет, созвонимся в четверг?', thread_lang: 'en' })
    const label = copy.card.translated.from('en')
    expect(label).toContain(copy.card.translated.from('en'))
    const page = msgPages(c).join('\n')
    expect(page.indexOf('Hi, shall we talk')).toBeLessThan(page.indexOf(label))
    expect(page).toContain('Привет, созвонимся в четверг?')
    expect(copy.card.translated.from('zz')).not.toBe(label)
  })

  it('reply translation is shown, but the sent text stays the original', () => {
    const c = base({ reply_translation: 'Yes, Thursday works for me.' })
    expect(replyShownPages(c).join('\n')).toContain(copy.card.translated.forYou)
    expect(replyShownPages(c).join('\n')).toContain('Yes, Thursday works')
    expect(replyPages(c).join('')).toBe(renderText(c))
    expect(replyPages(c).join('')).not.toContain('Yes, Thursday')
    expect(c.actions[0]).toMatchObject({ text: LONG })
  })

  it('tap before the end of the original paginates, does not send', () => {
    const c = base({
      reply_translation: 'Yes, Thursday works for me.',
      translation: 'x',
      thread_lang: 'en',
    })
    let s = stateOf(c)
    const steps = readPages(c)
    expect(steps).toBeGreaterThan(2)
    // первый тап открывает «Показать целиком», остальные листают; на последней странице тап отправляет
    for (let i = 0; i < steps; i++) {
      const r = tap(s)
      expect(r.effects.some((f) => f.kind === 'decide')).toBe(false)
      expect(r.state.screen).toBe('card')
      s = r.state
    }
    const last = tap(s)
    expect(last.effects.some((f) => f.kind === 'decide')).toBe(true)
  })

  it('a long translation adds reading steps after the original', () => {
    expect(readPages(base({ reply_translation: LONG }))).toBeGreaterThan(readPages(base()))
  })

  it('label is never the last line of a page: it sits with the first line of the translation', () => {
    const label = copy.card.translated.forYou
    for (let n = 1; n <= 8; n++) {
      const c = base({
        preview: 'x'.repeat(46 * n),
        actions: [
          { kind: 'tg.send_message', chat_id: '1', chat_title: 'D', text: 'x'.repeat(46 * n) },
        ],
        reply_translation: 'tr tr tr',
      })
      for (const p of replyShownPages(c)) {
        const ls = p.split('\n').map((l) => l.trimEnd())
        const k = ls.findIndex((l) => l.startsWith(label))
        if (k >= 0) expect(k).toBeLessThan(ls.length - 1)
      }
    }
  })

  it('incoming: label never ends a page (body of 1..8 lines)', () => {
    const label = copy.card.translated.from('uz')
    for (let n = 1; n <= 8; n++) {
      const c = base({
        incoming: 'x'.repeat(46 * n),
        translation: 'tr '.repeat(60),
        thread_lang: 'uz',
      })
      for (const p of msgPages(c)) {
        const ls = p.split('\n').filter((l) => !l.startsWith('…'))
        const k = ls.findIndex((l) => l.startsWith(label))
        if (k >= 0) expect(k, `n=${n}\n${p}`).toBeLessThan(ls.length - 1)
      }
    }
  })
})

describe("S2' column: the incoming translation beats the draft translation (after3, ru)", () => {
  it('a 3-line incoming translation stays whole; the draft translation moves to «Show whole»', () => {
    const c = base({
      from: 'Dilshod',
      incoming: "Juma kuni soat 15:00 da uchrashsak bo'ladimi? Ofisga kelasizmi?",
      translation:
        'Можем ли мы встретиться в пятницу в 15:00? Вы придёте в офис или лучше созвониться?',
      thread_lang: 'uz',
      preview:
        "Juma kuni 15:00 da ofisda bo'laman, kelishdik. Hujjatlarni ham olib kelaman, shartnomani birga ko'rib chiqamiz.",
      reply_translation: 'В пятницу в 15:00 буду в офисе.',
    })
    const v = cardView(c)
    expect(v.reply.split('\n')).toHaveLength(3) // колонке тесно: 3 строки черновика + сноска
    expect(v.msg).not.toMatch(/…|ещё|more/)
    expect(v.msg.replace(/\n/g, ' ')).toContain('лучше созвониться?')
    expect(v.trn).toBe('')
    expect(v.cut).toBe(true) // перевод черновика доступен в «Целиком»
  })
})
