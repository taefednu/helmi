import { describe, expect, it } from 'vitest'
import { copy, dictionaries } from '../../copy'
import { BUDGET, graphemes } from '../../lib/budget'
import { seedAgentDraft } from '../../mocks/seed'
import { initialState, type AppState } from '../../state/machine'
import { pageFor, type PageSpec } from './index'

const draft = seedAgentDraft()
const longDraft = {
  ...draft,
  spec: { ...draft.spec, name: 'Очень длинное имя агента' },
  understood: {
    where: 'Ж'.repeat(90),
    does: 'Ы'.repeat(90),
    calls: 'Ф'.repeat(90),
  },
}
const s11 = (d: typeof draft): AppState => ({
  ...initialState('idle'),
  screen: 'newagent',
  draft: { id: d.draft_id, ...d },
})
const text = (p: PageSpec): string => p.containers.map((c) => c.content).join('\n')
const len = (x: string): number => graphemes(x).length

function sane(p: PageSpec): void {
  expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
  for (const c of p.containers) expect(c.y + c.h).toBeLessThanOrEqual(288)
}

describe.each(['ru', 'en'] as const)('S11 / S12 copy (%s)', (lang) => {
  const t = dictionaries[lang]
  it('header holds the name in quotes within BUDGET.header, even for a long name', () => {
    const h = t.newAgent.header(longDraft.spec.name)
    expect(len(h)).toBeLessThanOrEqual(BUDGET.header)
    expect(h).toMatch(/[»”]$/)
  })
  it('an assumed line ends with the mark and fits BUDGET.line; a stated line has no mark', () => {
    const marked = t.newAgent.line('Ж'.repeat(90), true, t.newAgent.assumed)
    expect(marked.endsWith(t.newAgent.assumed)).toBe(true)
    expect(len(marked)).toBeLessThanOrEqual(BUDGET.line)
    expect(t.newAgent.line('Слежу за чатами', false, t.newAgent.assumed)).toBe('Слежу за чатами')
  })
  it('S12 title and phrase fit BUDGET.line', () => {
    expect(len(t.remembered.title('Я'.repeat(20)))).toBeLessThanOrEqual(BUDGET.line)
    expect(len(t.remembered.what('Я'.repeat(60)))).toBeLessThanOrEqual(BUDGET.line)
  })
  it('hints follow the UX doc: create on tap, adjust on hold', () => {
    expect(t.newAgent.hint).toBe(
      lang === 'ru' ? 'Тап — создать · Удерживай — поправить' : 'Tap — create · Hold — adjust',
    )
    expect(t.newAgent.assumed).toBe(lang === 'ru' ? ' (предположил)' : ' (assumed)')
  })
})

describe('S11 «Понял так»', () => {
  const page = pageFor(s11(draft))
  it('shows name, lead, three lines and the hint; one input container', () => {
    sane(page)
    expect(page.containers.find((c) => c.name === 'hdr')?.content).toBe(
      copy.newAgent.header(draft.spec.name),
    )
    expect(page.containers.find((c) => c.name === 'lead')?.content).toBe(copy.newAgent.understood)
    const body = page.containers.find((c) => c.name === 'body')?.content ?? ''
    expect(body.split('\n')).toHaveLength(3)
    expect(page.containers.find((c) => c.name === 'hint')?.content).toBe(copy.newAgent.hint)
  })
  it('marks only the line whose fields were assumed (scope → «where»)', () => {
    const lines = (page.containers.find((c) => c.name === 'body')?.content ?? '').split('\n')
    expect(lines[0]?.endsWith(copy.newAgent.assumed)).toBe(true)
    expect(lines[1]).not.toContain(copy.newAgent.assumed)
    expect(lines[2]).not.toContain(copy.newAgent.assumed)
  })
  it('every assumed field marks its own line', () => {
    const all = pageFor(
      s11({ ...draft, assumed: ['scope', 'instruction', 'when_to_call'] as typeof draft.assumed }),
    )
    const lines = (all.containers.find((c) => c.name === 'body')?.content ?? '').split('\n')
    for (const l of lines) expect(l.endsWith(copy.newAgent.assumed)).toBe(true)
    const none = pageFor(s11({ ...draft, assumed: [] }))
    expect(text(none)).not.toContain(copy.newAgent.assumed)
  })
  it('stays inside the screen budget with the longest draft', () => {
    const p = pageFor(s11({ ...longDraft, assumed: ['scope', 'instruction', 'when_to_call'] }))
    sane(p)
    expect(len(text(p))).toBeLessThanOrEqual(BUDGET.screen)
  })
  it('every «Понял так» line fits 46 even when the backend sends 66', () => {
    const p = pageFor(s11({ ...longDraft, assumed: ['scope'] }))
    const body = p.containers.find((c) => c.name === 'body')?.content ?? ''
    for (const line of body.split('\n')) expect(len(line)).toBeLessThanOrEqual(46)
  })
})

describe('S12 «Запомнил»', () => {
  const s: AppState = {
    ...initialState('idle'),
    screen: 'remembered',
    remembered: { name: 'Клиенты', text: 'Писать сухо, без извинений' },
  }
  const page = pageFor(s)
  it('is a centered frame with the name line and the backend phrase', () => {
    sane(page)
    const frame = page.containers.find((c) => c.name === 'frame')
    expect(frame?.borderWidth).toBe(2)
    expect(frame && frame.x * 2 + frame.w).toBe(576) // по центру
    expect(page.containers.find((c) => c.name === 'what')?.content).toBe(
      copy.remembered.title('Клиенты'),
    )
    expect(page.containers.find((c) => c.name === 'phrase')?.content).toBe(
      'Писать сухо, без извинений',
    )
    expect(len(text(page))).toBeLessThanOrEqual(BUDGET.screen)
  })
})

describe('toast «Агент создан»', () => {
  it('has the title and the phone hint', () => {
    const p = pageFor({ ...initialState('idle'), screen: 'created' })
    expect(text(p)).toContain(copy.newAgent.created)
    expect(text(p)).toContain(copy.newAgent.createdHint)
  })
})
