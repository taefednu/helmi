import { describe, expect, it } from 'vitest'
import type { Item } from '../api/types'
import { APPROVE_GUARD_MS } from '../config'
import { copy } from '../copy'
import { seedItems } from '../mocks/seed'
import { pageFor } from '../ui/screens'
import type { AppEvent, Effect } from './events'
import { initialState, reduce, type AppState } from './machine'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const [seedItem] = seedItems(NOW) as [Item]
const note: Item = {
  ...seedItem,
  id: 'note-1',
  state: 'needs_you',
  was: 'Агент передаёт это тебе',
  now: '',
}
delete note.card_id
delete note.ask

const tap: AppEvent = { kind: 'gesture', gesture: 'tap' }

const onS7 = (it: Item, screenMs = APPROVE_GUARD_MS): AppState => ({
  ...initialState('idle'),
  screen: 'item',
  agentId: it.agent_id,
  items: [it],
  itemId: it.id,
  screenMs,
})

/** Выбранный пункт меню дела (S7): рамка `sel`. */
const hint = (s: AppState) => pageFor(s).containers.find((c) => c.name === 'sel')?.content

describe('S7 of a note item (call_user): tap = «Понял»', () => {
  it('shows «Tap — got it»; tap sends item_dismiss for that item and goes back to S6', () => {
    const s = onS7(note)
    expect(hint(s)).toBe(copy.card.pick(copy.agent.did.note))
    const r = reduce(structuredClone(s), tap)
    expect(r.effects).toEqual<Effect[]>([{ kind: 'item_dismiss', itemId: 'note-1' }])
    expect(r.state).toMatchObject({ screen: 'agent', itemId: null })
  })

  it('brightness follows glasses-ux-v2 S7: header 2, the note text 3 (a normal «was» stays 2)', () => {
    const b = (it: Item) =>
      Object.fromEntries(pageFor(onS7(it)).containers.map((c) => [c.name, c.brightness] as const))
    expect(b(note)).toMatchObject({ hdr: 2, was: 3, rest: 1 })
    expect(b({ ...note, ask: 'Remind them now?' })).toMatchObject({ hdr: 2, was: 2 })
  })

  it('the tap right after opening is ignored (guard)', () => {
    expect(reduce(structuredClone(onS7(note, 0)), tap).effects).toEqual([])
  })

  it('items with a question or a card are not notes', () => {
    const asked = onS7({ ...note, ask: 'Remind them now?' })
    expect(hint(asked)).toBe(copy.card.pick(copy.agent.act('Remind them now?')))
    expect(reduce(structuredClone(asked), tap).effects).toEqual([
      { kind: 'item_act', itemId: 'note-1' },
    ])
    const done = onS7({ ...note, state: 'done' })
    // сделанное без чека: действия нет, первый пункт — «Сказать иначе» (тап не отправляет ничего)
    expect(hint(done)).toBe(copy.card.pick(copy.card.act.back))
    expect(reduce(structuredClone(done), tap).effects).toEqual([])
  })
})
