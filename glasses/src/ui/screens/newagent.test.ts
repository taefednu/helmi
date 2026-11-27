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
  it('S12 title and phrase fit BUDGET.line', () => {
    expect(len(t.remembered.title('Я'.repeat(20)))).toBeLessThanOrEqual(BUDGET.line)
    expect(len(t.remembered.what('Я'.repeat(60)))).toBeLessThanOrEqual(BUDGET.line)
  })
  it('hire menu follows glasses-ux-v3: ▶ Hire · Adjust · Cancel, and the «rest» phrase on phone', () => {
    expect(t.newAgent.hireRow(0)).toBe(
      lang === 'ru' ? '▶ Нанять   Поправить   Отмена' : '▶ Hire   Adjust   Cancel',
    )
    if (lang === 'ru')
      expect(t.newAgent.rest).toEqual(['Остальное додумаю', 'Хочешь — уточни на телефоне'])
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
    const flat = body.replace(/\n/g, ' ')
    for (const k of ['where', 'does', 'calls'] as const) expect(flat).toContain(draft.understood[k])
    expect(page.containers.find((c) => c.name === 'hint')?.content).toBe(copy.newAgent.hireRow(0))
  })
  it('marks only the row whose fields were assumed (scope → «where»)', () => {
    const body = page.containers.find((c) => c.name === 'body')?.content ?? ''
    expect(body.replace(/\n/g, ' ').split(copy.newAgent.assumed)).toHaveLength(2)
    expect(
      body.replace(/\n/g, ' ').startsWith(draft.understood.where + copy.newAgent.assumed),
    ).toBe(true)
  })
  it('every assumed field marks its own row', () => {
    const all = pageFor(
      s11({ ...draft, assumed: ['scope', 'instruction', 'when_to_call'] as typeof draft.assumed }),
    )
    const body = all.containers.find((c) => c.name === 'body')?.content ?? ''
    expect(body.replace(/\n/g, ' ').split(copy.newAgent.assumed)).toHaveLength(4)
    const none = pageFor(s11({ ...draft, assumed: [] }))
    expect(text(none)).not.toContain(copy.newAgent.assumed)
  })
  it('stays inside the screen budget with the longest draft', () => {
    const p = pageFor(s11({ ...longDraft, assumed: ['scope', 'instruction', 'when_to_call'] }))
    sane(p)
    expect(len(text(p))).toBeLessThanOrEqual(BUDGET.screen)
  })
  it('every «Понял так» line fits 46 even when the backend sends 90 in one word', () => {
    const p = pageFor(s11({ ...longDraft, assumed: ['scope'] }))
    const body = p.containers.find((c) => c.name === 'body')?.content ?? ''
    for (const line of body.split('\n')) expect(len(line)).toBeLessThanOrEqual(46)
  })
  const wordy = (n: number): string => Array.from({ length: n }, (_, i) => `слово${i}`).join(' ')
  const bodyOf = (d: typeof draft): string =>
    pageFor(s11(d)).containers.find((c) => c.name === 'body')?.content ?? ''
  it('a row longer than 46 wraps at a word boundary instead of being cut with «…»', () => {
    const where = 'Слежу за чатами из папки «Работа» и ещё за рабочими группами'
    const body = bodyOf({ ...draft, assumed: [], understood: { ...draft.understood, where } })
    expect(body.replace(/\n/g, ' ')).toContain(where)
    expect(body).not.toContain('…')
    expect(body.split('\n').length).toBeGreaterThan(3)
    for (const line of body.split('\n')) expect(len(line)).toBeLessThanOrEqual(46)
  })
  it('too long for two lines: cut at a word, «…», mark kept, at most 6 lines, none over 46', () => {
    const body = bodyOf({
      ...draft,
      assumed: ['scope'],
      understood: { where: wordy(40), does: wordy(40), calls: wordy(40) },
    })
    const lines = body.split('\n')
    expect(lines.length).toBeLessThanOrEqual(6)
    for (const l of lines) expect(len(l)).toBeLessThanOrEqual(46)
    for (const w of body.replaceAll('…', ' ').split(/\s+/))
      expect(w).toMatch(/^(слово\d+|\(assumed\)|\(предположил\))?$/)
    expect(lines[1]?.endsWith(copy.newAgent.assumed.trim())).toBe(true)
    expect(lines[1]).toContain('…')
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
    const p = pageFor({
      ...initialState('idle'),
      screen: 'created',
      hired: { name: 'Клиенты', hero: null },
    })
    expect(text(p)).toContain(copy.newAgent.hired('Клиенты'))
    expect(text(p)).toContain(copy.newAgent.createdHint)
  })
})
