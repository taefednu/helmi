import { describe, expect, it } from 'vitest'
import type { Card } from '../../api/types'
import { doneLines } from './done'

const card = (actions: Card['actions']): Card => ({
  id: 'c1',
  version: 1,
  status: 'done',
  created_at: '2026-11-26T10:00:00+05:00',
  source: 'incoming',
  from: 'Sam',
  gist: 'g',
  proposal: 'p',
  preview: 'x',
  actions,
})

describe('doneLines: итог на языке интерфейса, а не английский summary сервера', () => {
  const send = { kind: 'tg.send_message', chat_id: '1', chat_title: 'Sam', text: 'ok' } as const
  const ev = {
    kind: 'cal.create_event',
    title: 'Lunch',
    start: new Date(2026, 10, 28, 16, 30).toISOString(),
    end: new Date(2026, 10, 28, 17, 30).toISOString(),
  } as const

  it('ru', () => {
    const out = doneLines(card([send, ev]), ['Sent to Sam', 'Event: Sat 16:30'], 'ru')
    expect(out[0]).toBe('Отправлено: Sam')
    expect(out[1]).toMatch(/^Встреча: .+, 16:30$/)
    expect(out[1]).not.toMatch(/Sat/)
  })
  it('en', () => {
    expect(doneLines(card([send, ev]), [], 'en')).toEqual(['Sent to Sam', 'Event: Sat 16:30'])
  })
  it('письмо Gmail: «Отправлено: имя»', () => {
    const mail = {
      kind: 'gmail.send',
      message_id: 'm1',
      to_name: 'Alina',
      to_email: 'a@x.com',
      text: 'ok',
    } as const
    expect(doneLines(card([mail]), [], 'ru')).toEqual(['Отправлено: a@x.com'])
  })
  it('нет карточки: summary сервера как есть', () => {
    expect(doneLines(undefined, ['x'], 'ru')).toEqual(['x'])
  })
})
