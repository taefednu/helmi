import { afterEach, describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, setLang, type Lang } from '../../copy'
import { setBigTextSupport } from '../../lib/bigtext'
import { seedAgents, seedItems } from '../../mocks/seed'
import { initialState, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { itemScreen } from './item'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const ID = 'seed-item-errands-alina'
const open = (patch: Record<string, unknown>): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items: seedItems(NOW).map((i) => (i.id === ID ? { ...i, ...patch } : i)),
  agents: seedAgents(NOW),
  screen: 'item',
  agentId: 'errands',
  itemId: ID,
})
const sel = (s: AppState) => fitPage(itemScreen(s)).containers.find((c) => c.name === 'sel')

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

describe('S7 menu: the short act of the item', () => {
  it.each(['en', 'ru'] as const)('%s: act is the menu item', (lang: Lang) => {
    setLang(lang)
    expect(sel(open({ act: 'Offer 16:30' }))?.content).toBe(copy.card.pick('Offer 16:30'))
  })

  it.each(['en', 'ru'] as const)(
    '%s: no act: the common verb, the ask goes to the body',
    (lang) => {
      setBigTextSupport(true)
      setLang(lang)
      const ask = 'Offer 16:30?'
      const s = open({ act: undefined, ask })
      expect(sel(s)?.content).toBe(copy.card.pick(copy.agent.did.act))
      expect(fitPage(itemScreen(s)).containers.find((c) => c.name === 'detail')?.content).toContain(
        ask,
      )
    },
  )

  it.each(['en', 'ru'] as const)('%s: a 200-char ask: the whole menu still fits', (lang) => {
    setBigTextSupport(true)
    setLang(lang)
    const p = fitPage(itemScreen(open({ act: undefined, ask: 'вопрос '.repeat(29).trim() })))
    expect(p.containers.filter((c) => overflows(c)).map((c) => c.name)).toEqual([])
    expect(p.containers.find((c) => c.name === 'sel')?.content).toBe(
      copy.card.pick(copy.agent.did.act),
    )
    expect(p.containers.find((c) => c.name === 'rest')).toBeDefined()
  })
})
