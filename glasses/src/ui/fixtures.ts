import type { Card } from '../api/types'

export const SECRET = 'top-secret-gist-text'

/** Минимальная карточка для тестов экранов и рендера. */
export const mk = (i: number, over: Partial<Card> = {}): Card => ({
  id: `c${i}`,
  version: 1,
  status: 'pending',
  created_at: '2026-11-26T10:00:00+05:00',
  source: 'incoming',
  from: 'Amal',
  gist: 'Asks to meet',
  proposal: 'Reply',
  preview: 'Sure',
  actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Amal', text: 'Sure' }],
  ...over,
})
