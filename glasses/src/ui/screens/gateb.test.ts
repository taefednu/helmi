import { afterEach, describe, expect, it } from 'vitest'
import { isMenuNameWithinLimit } from '@evenrealities/even_hub_sdk'
import type { AgentTile, Card } from '../../api/types'
import { copy, getLang, pseudo, setLang } from '../../copy'
import { initialState, moreTiles, tileRows, type AppState } from '../../state/machine'
import { menuItems } from '../menu'
import { pageFor } from './index'

const tile = (id: string, line = 'Calm'): AgentTile => ({
  id,
  name: id,
  icon_key: 'generic',
  line,
  needs_you: 0,
})
const home = (agents: AgentTile[]): AppState => ({ ...initialState('idle'), agents })
const card: Card = {
  id: 'c1',
  version: 1,
  status: 'pending',
  created_at: '2026-11-26T10:00:00Z',
  source: 'incoming',
  from: 'Dina',
  gist: 'g',
  proposal: 'p',
  preview: 'Sure',
  actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Dina', text: 'Sure' }],
}
const hintOf = (queue: Card[], index: number) =>
  pageFor({
    ...initialState('idle'),
    screen: 'card',
    queue,
    cardId: queue[index]?.id ?? null,
    index,
  }).containers.find((c) => c.name === 'hint')?.content

afterEach(() => setLang('en'))

describe('gate B UX', () => {
  it('S1 status: cut at a word boundary, ellipsis after a whole word', () => {
    setLang('ru')
    const s = copy.idle.status('Alina ответила — нужно твоё решение сегодня')
    expect(s.endsWith('…')).toBe(true)
    expect(s).toBe('Alina ответила…')
    expect(s.length).toBeLessThanOrEqual(22)
  })

  it('S1 «+ New agent»: a separate label, the plus on its own line, no wrap inside a word', () => {
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      expect(copy.idle.newAgent(false).trim()).toBe('+')
      expect(copy.idle.newAgentLabel.length).toBeLessThanOrEqual(11)
      const last = pageFor(home([tile('a')])).containers.find((c) => c.name === 't2')
      expect(last?.content.split('\n')).toHaveLength(2)
    }
  })

  it('«More N» on home equals the rows of the «More agents» list', () => {
    for (const n of [4, 5, 9]) {
      const s = home(Array.from({ length: n }, (_, i) => tile('a' + i)))
      const more = tileRows(s).find((r) => r.kind === 'more')
      expect(more).toMatchObject({ n: moreTiles(s).length })
      expect(
        pageFor({ ...s, screen: 'more' })
          .containers.find((c) => c.name === 'list')
          ?.content.split('\n'),
      ).toHaveLength(Math.min(n - 2, 6))
    }
  })

  it("S2': no hint line on the card (swipe = next card, double tap = menu): the same on the last card and not", () => {
    const two = [card, { ...card, id: 'c2' }]
    for (const [cards, at] of [
      [[card], 0],
      [two, 1],
      [two, 0],
    ] as const)
      expect(hintOf([...cards], at)).toBeUndefined()
  })

  it('S20 pairing: the code is its own bright container with blank lines around, one input', () => {
    const p = pageFor({ ...initialState('pairing'), pairing: { code: '123456', url: 'x' } })
    const code = p.containers.find((c) => c.name === 'code')
    expect(code?.content).toBe(`\n${copy.pairing.code('123456')}\n`)
    expect(code?.brightness).toBe(4)
    expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
    expect(p.containers.find((c) => c.name === 'ask')?.content).toBe(copy.pairing.ask)
  })

  it('xx: menu items are not stretched and fit the SDK limit', () => {
    setLang('xx')
    expect(getLang()).toBe('xx')
    expect(copy.menu.stopReading).toBe('Stop reading chat')
    expect(pseudo('abc')).not.toBe('abc')
    const s: AppState = {
      ...initialState('idle'),
      screen: 'card',
      queue: [{ ...card, has_photo: true }],
      cardId: 'c1',
    }
    for (const i of menuItems(s)) expect(isMenuNameWithinLimit(i.itemName), i.itemName).toBe(true)
  })
})
