import { describe, expect, it } from 'vitest'
import { ServerEvent } from '../api/types'
import { itemScreen } from '../ui/screens/item'
import type { AppEvent } from './events'
import { initialState, reduce } from './machine'

// F28-3 / S18: бэкенд (live.py → hub.item_put, затем hub.group_digest) кладёт сводку группы как дело
// `gd-<chat_id>` Входящих и шлёт его кадром item.upsert; кадр group.digest несёт ту же строку `line`.
// Очки читают дело, поэтому второй путь не нужен. Тест закрепляет это.
// Нагрузка — ровно та, что собирает backend/nod/live.py (agent_id inbox, was '').
const digestFrame = (line: string, at: string) => ({
  type: 'item.upsert',
  payload: {
    id: 'gd--1001',
    agent_id: 'inbox',
    with: 'Команда',
    state: 'needs_you',
    title: 'Сводка группы',
    line,
    was: '',
    now: line,
    updated_at: at,
  },
})
const frame = (f: ReturnType<typeof digestFrame>): AppEvent => ({
  kind: 'server',
  event: ServerEvent.parse(f),
})

describe('F28-3: group digest arrives as an item', () => {
  it('the glasses schema accepts the backend payload and S7 shows the line', () => {
    const line = 'Команда: Обсудили релиз и обед Ждут тебя: 8'
    let s = reduce(initialState('idle'), frame(digestFrame(line, '2026-11-28T10:00:00Z'))).state
    expect(s.items.filter((i) => i.id === 'gd--1001')).toHaveLength(1)
    s = { ...s, screen: 'item', itemId: 'gd--1001' }
    const text = itemScreen(s)
      .containers.map((c) => c.content)
      .join('\n')
    expect(text).toContain('Обсудили релиз')
  })

  it('a second digest of the same group replaces the first', () => {
    const a = frame(digestFrame('Команда: раз. Ждут тебя: 2', '2026-11-28T10:00:00Z'))
    const b = frame(digestFrame('Команда: два. Ждут тебя: 5', '2026-11-28T12:00:00Z'))
    const s = [a, b].reduce((st, e) => reduce(st, e).state, initialState('idle'))
    const got = s.items.filter((i) => i.id === 'gd--1001')
    expect(got).toHaveLength(1)
    expect(got[0]?.line).toBe('Команда: два. Ждут тебя: 5')
  })
})
