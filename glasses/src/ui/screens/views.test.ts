import { describe, expect, it } from 'vitest'
import { copy, dictionaries } from '../../copy'
import { BUDGET, graphemes } from '../../lib/budget'
import { seedAgents, seedItems } from '../../mocks/seed'
import { initialState, promptChunks, type AppState } from '../../state/machine'
import { COMPACT_ON_SCREEN } from './agent'
import { pageFor, type PageSpec } from './index'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const items = seedItems(NOW)
const agents = seedAgents(NOW)
const base = (over: Partial<AppState>): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items,
  agents,
  ...over,
})
const pitch = items.find((i) => i.id === 'seed-item-pitcher-pitch')

function sane(p: PageSpec): void {
  expect(p.containers.length).toBeLessThanOrEqual(8)
  expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
  const ids = [...p.containers.map((c) => c.id), ...(p.images ?? []).map((i) => i.id)]
  expect(new Set(ids).size).toBe(ids.length)
  for (const c of p.containers) expect(c.y + c.h).toBeLessThanOrEqual(288)
}

describe('F14 compact: one line per item', () => {
  const page = pageFor(base({ screen: 'agent', agentId: 'digest' }))
  const rows = page.containers.filter((c) => c.name.startsWith('item'))
  it('has COMPACT_ON_SCREEN single-line rows with a state mark, tap target intact', () => {
    sane(page)
    expect(rows).toHaveLength(
      Math.min(COMPACT_ON_SCREEN, items.filter((i) => i.agent_id === 'digest').length),
    )
    const filled = rows.filter((r) => r.content !== '')
    expect(filled).toHaveLength(items.filter((i) => i.agent_id === 'digest').length)
    for (const r of filled) {
      expect(r.content).not.toContain('\n')
      expect(r.content).toMatch(/[★◐■]/)
      expect(graphemes(r.content).length).toBeLessThanOrEqual(BUDGET.line)
    }
  })
  it('cards agents keep two lines per row', () => {
    const p = pageFor(base({ screen: 'agent', agentId: 'errands' }))
    expect(p.containers.filter((c) => c.name.startsWith('item'))).toHaveLength(3)
    expect(p.containers.find((c) => c.name === 'item1')?.content).toContain('\n')
  })
  it('a long title stays on one line within the budget', () => {
    const long = items.map((i) => ({ ...i, title: 'Я'.repeat(80) }))
    for (const r of pageFor(base({ screen: 'agent', agentId: 'digest', items: long })).containers)
      expect(graphemes(r.content).length).toBeLessThanOrEqual(BUDGET.line)
  })
})

describe('F14 prompter (S14)', () => {
  const at = (chunk: number) =>
    base({ screen: 'item', agentId: 'pitcher', itemId: pitch?.id ?? null, chunk })
  it('the pitch is split into several chunks within the budget', () => {
    const chunks = promptChunks(at(0))
    expect(chunks.length).toBeGreaterThan(2)
    for (const c of chunks)
      expect(graphemes(c.trimEnd()).length).toBeLessThanOrEqual(BUDGET.prompter)
  })
  it('screen: header, counter, body of at most 7 lines, hint; one input container', () => {
    const total = promptChunks(at(0)).length
    for (let k = 0; k < total; k++) {
      const p = pageFor(at(k))
      sane(p)
      expect(p.containers.find((c) => c.name === 'hdr')?.content).toContain(
        copy.agent.prompter.pos(k + 1, total),
      )
      const body = p.containers.find((c) => c.name === 'lines')?.content ?? ''
      expect(body.split('\n').length).toBeLessThanOrEqual(7)
      expect(p.containers.find((c) => c.name === 'hint')?.content).toBe(
        copy.agent.prompter.hint(k === total - 1),
      )
    }
  })
  it('counter and hints in ru and en fit the budgets', () => {
    expect(dictionaries.ru.agent.prompter.pos(2, 5)).toBe('2 из 5')
    expect(dictionaries.en.agent.prompter.pos(2, 5)).toBe('2 of 5')
    for (const d of Object.values(dictionaries))
      for (const last of [true, false])
        expect(graphemes(d.agent.prompter.hint(last)).length).toBeLessThanOrEqual(BUDGET.line)
  })
  it('every hint, the last page too, spells out «rehearse aloud» (rule 2: no shortening)', () => {
    expect(dictionaries.ru.agent.prompter.hint(true)).toBe('Удерживай — репетиция вслух')
    expect(dictionaries.ru.agent.prompter.hint(false)).toContain('репетиция вслух')
    for (const last of [true, false])
      expect(dictionaries.en.agent.prompter.hint(last)).toContain('rehearse aloud')
  })
  it('a chunk index past the end is clamped (item shrank after an upsert)', () => {
    const p = pageFor(at(99))
    const total = promptChunks(at(0)).length
    expect(p.containers.find((c) => c.name === 'hdr')?.content).toContain(
      copy.agent.prompter.pos(total, total),
    )
  })
  it('an agent without display_mode still gets the cards item screen', () => {
    const p = pageFor(
      base({ screen: 'item', agentId: 'errands', itemId: 'seed-item-errands-alina' }),
    )
    expect(p.containers.map((c) => c.name).sort()).toEqual(
      ['hdr', 'time', 'chain', 'was', 'now', 'cname', 'sel', 'rest'].sort(),
    ) // F23: the seed item came down a chain; the gist picture needs canvas, none here
  })
})
