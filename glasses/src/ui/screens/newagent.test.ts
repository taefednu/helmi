import { describe, expect, it } from 'vitest'
import { copy, dictionaries } from '../../copy'
import { BUDGET, graphemes, textPx } from '../../lib/budget'
import { CARD_LINE } from '../reply'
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
const withoutTrial: typeof draft = { ...draft }
delete withoutTrial.trial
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
  it('hire menu follows glasses-ux-v3: Hire · Adjust · Cancel, and the «rest» phrase on phone', () => {
    expect(t.newAgent.hire).toEqual(
      lang === 'ru' ? ['Нанять', 'Поправить', 'Отмена'] : ['Hire', 'Adjust', 'Cancel'],
    )
    if (lang === 'ru')
      expect(t.newAgent.rest).toEqual(['Остальное додумаю', 'Хочешь — уточни на телефоне'])
  })
  it('~ marks a guess; one dim footnote explains it', () => {
    expect(t.newAgent.assumed).toBe(' ~')
    expect(t.newAgent.assumedNote).toBe(
      lang === 'ru' ? '~ додумал, поправь на телефоне' : '~ my guess, edit on the phone',
    )
  })
  it('trial line: «recent messages», not «yesterday»; Russian plural', () => {
    const line = (n: number) => t.newAgent.trial(n)
    expect(line(4)).toBe(
      lang === 'ru'
        ? 'На последних сообщениях сделал бы это 4 раза'
        : "On your recent messages I'd have done this 4 times",
    )
    if (lang === 'ru') {
      expect(line(1)).toMatch(/1 раз$/)
      expect(line(5)).toMatch(/5 раз$/)
      expect(line(22)).toMatch(/22 раза$/)
    } else expect(line(1)).toMatch(/1 time$/)
    expect(line(4)).not.toMatch(/вчера|yesterday/i)
  })
})

describe('S11 «Понял так»', () => {
  const page = pageFor(s11(draft))
  const get = (p: PageSpec, n: string) => p.containers.find((c) => c.name === n)
  it('no «Понял так:» line and no header; three lines, the menu, one input container', () => {
    sane(page)
    expect(page.containers.some((c) => c.name === 'hdr')).toBe(false)
    expect(text(page)).not.toContain('Understood')
    expect(text(page)).not.toContain('Понял так')
    const flat = (get(page, 'body')?.content ?? '').replace(/\n/g, ' ')
    for (const k of ['where', 'does', 'calls'] as const) expect(flat).toContain(draft.understood[k])
    expect(get(page, 'sel')?.content).toBe(copy.card.pick(copy.newAgent.hire[0] ?? ''))
    expect(get(page, 'sel')?.borderWidth).toBe(1)
  })
  it('the footnote is one dim line in the text column (x >= 156), never under the picture; no room — no footnote', () => {
    const roomy = pageFor(
      s11({ ...withoutTrial, understood: { where: 'a', does: 'b', calls: 'c' } }),
    )
    const note = get(roomy, 'guess')
    expect(note?.x).toBeGreaterThanOrEqual(156)
    expect(note?.content).not.toContain('\n')
    const tight = pageFor(s11({ ...longDraft, assumed: ['scope'], trial: { count: 3 } }))
    for (const p of [roomy, tight]) {
      const sel = get(p, 'sel')
      for (const c of p.containers.filter((x) => ['body', 'guess', 'lead'].includes(x.name))) {
        expect(c.x, c.name).toBeGreaterThanOrEqual(156)
        expect(c.y + c.h, c.name).toBeLessThanOrEqual(sel?.y ?? 0)
      }
    }
  })
  it('the name of the hired agent sits under the picture, the layout is the S2 one', () => {
    expect(get(page, 'cname')?.content).toBe(draft.spec.name)
    expect(page.images?.[0]).toMatchObject({ x: 12, y: 12, w: 128, h: 128 })
    for (const c of page.containers.filter((x) => x.name !== 'cname' && x.name !== 'guess'))
      expect(c.x, c.name).toBeGreaterThanOrEqual(156)
  })
  it('the agent persona is shown: a hero by key, a built avatar via its parts, never the «?» rookie', () => {
    const hero = pageFor(s11({ ...draft, persona: { avatar: { kind: 'hero', key: 'seller' } } }))
    expect(hero.images?.[0]?.character?.name).toBe('seller')
    expect(hero.images?.[0]?.built).toBeUndefined()
    const parts = { head: 'round', top: 'cap' }
    const built = pageFor(s11({ ...draft, persona: { avatar: { kind: 'built', parts } } }))
    expect(built.images?.[0]?.built).toEqual(parts)
    expect(built.images?.[0]).toMatchObject({ w: 128, h: 128, x: 12, y: 12 })
    expect(
      pageFor(s11({ ...draft, persona: { avatar: { kind: 'hero', key: 'seller' } } })).images?.[0]
        ?.character?.name,
    ).not.toBe('rookie')
  })
  it('marks only the row whose fields were assumed (scope → «where»); one footnote', () => {
    const body = get(page, 'body')?.content ?? ''
    expect(body.replace(/\n/g, ' ').split(copy.newAgent.assumed)).toHaveLength(2)
    expect(
      body.replace(/\n/g, ' ').startsWith(draft.understood.where + copy.newAgent.assumed),
    ).toBe(true)
    // с пробным прогоном 6 строк пунктов + сноска до меню не помещаются; без него сноска есть
    const noTrial = pageFor(s11({ ...withoutTrial }))
    expect(get(noTrial, 'guess')).toMatchObject({ brightness: 1 })
    expect(get(noTrial, 'guess')?.content).toBe(copy.newAgent.assumedNote)
    expect(get(pageFor(s11({ ...draft, assumed: [] })), 'guess')).toBeUndefined()
  })
  it('every assumed field marks its own row', () => {
    const all = pageFor(
      s11({ ...draft, assumed: ['scope', 'instruction', 'when_to_call'] as typeof draft.assumed }),
    )
    const body = get(all, 'body')?.content ?? ''
    expect(body.replace(/\n/g, ' ').split(copy.newAgent.assumed)).toHaveLength(4)
    const none = pageFor(s11({ ...draft, assumed: [] }))
    expect(text(none)).not.toContain(copy.newAgent.assumed)
  })
  it('trial: an accent line from draft.trial.count; without trial there is no line', () => {
    const t = pageFor(s11({ ...draft, trial: { count: 4 } }))
    expect(get(t, 'lead')).toMatchObject({ content: copy.newAgent.trial(4), brightness: 4 })
    expect(get(pageFor(s11(withoutTrial)), 'lead')).toBeUndefined()
    expect(get(pageFor(s11({ ...draft, trial: { count: 0 } })), 'lead')?.content).toBe(
      copy.newAgent.trial(0),
    )
  })
  it('the text column stacks without overlapping the menu, even with trial and the longest draft', () => {
    const p = pageFor(
      s11({
        ...longDraft,
        assumed: ['scope', 'instruction', 'when_to_call'],
        trial: { count: 12 },
      }),
    )
    sane(p)
    const sel = get(p, 'sel')
    for (const n of ['body', 'lead']) {
      const c = get(p, n)
      expect((c?.y ?? 0) + (c?.h ?? 0), n).toBeLessThanOrEqual(sel?.y ?? 0)
    }
    expect(p.images?.length).toBeLessThanOrEqual(4)
    expect(p.containers.length).toBeLessThanOrEqual(8)
  })
  it('every «Понял так» line fits the column (400 px) even when the backend sends 90 in one word', () => {
    const p = pageFor(s11({ ...longDraft, assumed: ['scope'] }))
    for (const line of (get(p, 'body')?.content ?? '').split('\n'))
      expect(textPx(line)).toBeLessThanOrEqual(CARD_LINE)
  })
  const wordy = (n: number): string => Array.from({ length: n }, (_, i) => `слово${i}`).join(' ')
  const bodyOf = (d: typeof draft): string => get(pageFor(s11(d)), 'body')?.content ?? ''
  it('a row wider than the column wraps at a word boundary instead of being cut with «…»', () => {
    const where = 'Слежу за чатами из папки «Работа» и группами'
    const body = bodyOf({ ...draft, assumed: [], understood: { ...draft.understood, where } })
    expect(body.replace(/\n/g, ' ')).toContain(where)
    expect(body).not.toContain('…')
    for (const line of body.split('\n')) expect(textPx(line)).toBeLessThanOrEqual(CARD_LINE)
  })
  it('too long for two lines: cut at a word, «…», mark kept, at most 6 lines, none wider than the column', () => {
    const body = bodyOf({
      ...draft,
      assumed: ['scope'],
      understood: { where: wordy(40), does: wordy(40), calls: wordy(40) },
    })
    const lines = body.split('\n')
    expect(lines.length).toBeLessThanOrEqual(6)
    for (const l of lines) expect(textPx(l)).toBeLessThanOrEqual(CARD_LINE)
    for (const w of body.replaceAll('…', ' ').split(/\s+/)) expect(w).toMatch(/^(слово\d+|~)?$/)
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
  it('the hired persona (built avatar parts) goes to the picture; the layout is the S2 one', () => {
    const parts = { head: 'round' }
    const p = pageFor({
      ...initialState('idle'),
      screen: 'created',
      hired: { name: 'Клиенты', hero: null, built: parts },
    })
    expect(p.images?.[0]).toMatchObject({ x: 12, y: 12, w: 128, h: 128, built: parts })
    for (const c of p.containers.filter((x) => x.name !== 'cname'))
      expect(c.x).toBeGreaterThanOrEqual(156)
  })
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
