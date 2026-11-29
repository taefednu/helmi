import { describe, expect, it } from 'vitest'
import { config } from '../../config'
import { copy, dictionaries, setLang } from '../../copy'
import { BUDGET, graphemes, textPx } from '../../lib/budget'
import { CARD_LINE } from '../reply'
import { seedAgentDraft } from '../../mocks/seed'
import { initialState, type AppState } from '../../state/machine'
import { pageFor, type PageSpec } from './index'
import { GRID } from './layout'
import { SEL_BORDER } from './page'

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
  it('no bare «~» ends the understood lines, and there is no separate footnote', () => {
    expect(t.newAgent.assumed).toBe('')
    expect('assumedNote' in t.newAgent).toBe(false)
  })
  it('trial line: digit, then «of last N — would act»; N is trial.scanned', () => {
    expect(t.newAgent.trial(4, 20)).toBe(
      lang === 'ru' ? '4 из 20 последних — сработал бы' : '4 of last 20 — would act',
    )
    expect(t.newAgent.trialOf(20)).toBe(
      lang === 'ru' ? 'из 20 последних — сработал бы' : 'of last 20 — would act',
    )
    expect(t.newAgent.trialOf(7)).toContain('7')
    expect(t.newAgent.trial(4, 20)).not.toMatch(/вчера|yesterday/i)
  })
  it('the trial hint is gone from the copy; the empty-chat reason is short', () => {
    expect(t.newAgent.noTrial.empty).toBe(
      lang === 'ru'
        ? 'Не проверил — за 48 часов сообщений нет'
        : 'Not checked — no messages in 48 hours',
    )
  })
})

describe('S11 «Понял так»', () => {
  const page = pageFor(s11(draft))
  const get = (p: PageSpec, n: string) => p.containers.find((c) => c.name === n)
  it('v4 grid without a canvas: header with the clock, every container on the GRID steps', () => {
    for (const lang of ['en', 'ru', 'xx'] as const) {
      setLang(lang)
      const states = [
        s11(draft),
        s11(withoutTrial),
        s11({ ...longDraft, assumed: ['scope'], trial: { count: 3 } }),
        { ...s11(draft), interview: { step: 'ask' as const, q: 0, cursor: 0, answers: [] } },
        { ...s11(draft), interview: { step: 'rest' as const, q: 0, cursor: 0, answers: [] } },
      ]
      for (const st of states) {
        const p = pageFor(st)
        sane(p)
        expect(get(p, 'hdr'), lang).toBeDefined()
        expect(get(p, 'time'), lang).toBeDefined()
        for (const c of p.containers) {
          const at = `${lang} ${c.name}`
          expect(c.padding + (c.borderWidth ?? 0), at).toBe(GRID.pad)
          if (c.y === GRID.head.y) expect(c.h, at).toBe(GRID.head.h)
          else if (c.y >= GRID.foot.y) expect([c.y, c.h], at).toEqual([GRID.foot.y, GRID.foot.h])
          else if (c.name !== 'cname') {
            expect((c.y - GRID.bodyY) % GRID.step, `${at} y`).toBe(0)
            expect((c.h - 2 * GRID.pad) % GRID.step, `${at} h`).toBe(0)
          }
        }
      }
    }
    setLang(config.lang)
  })
  it('no «Понял так:» line; three lines, the menu, one input container', () => {
    sane(page)
    expect(text(page)).not.toContain('Understood')
    expect(text(page)).not.toContain('Понял так')
    const flat = (get(page, 'body')?.content ?? '').replace(/\n/g, ' ')
    for (const k of ['where', 'does', 'calls'] as const) expect(flat).toContain(draft.understood[k])
    expect(get(page, 'sel')?.content).toBe(copy.card.pick(copy.newAgent.hire[0] ?? ''))
    expect(get(page, 'sel')?.borderWidth).toBe(SEL_BORDER)
  })
  it('there is no «~ guess» footnote in the column; the text column stays right of the picture and above the menu', () => {
    const tight = pageFor(s11({ ...longDraft, assumed: ['scope'], trial: { count: 3 } }))
    for (const p of [page, tight]) {
      expect(get(p, 'guess')).toBeUndefined()
      const sel = get(p, 'sel')
      for (const c of p.containers.filter((x) => ['body', 'lead'].includes(x.name))) {
        expect(c.x, c.name).toBeGreaterThanOrEqual(156)
        expect(c.y + c.h, c.name).toBeLessThanOrEqual(sel?.y ?? 0)
      }
    }
  })
  it('the name of the hired agent sits under the picture, the layout is the S2 one', () => {
    expect(get(page, 'cname')?.content).toContain(draft.spec.name)
    expect(page.images?.[0]).toMatchObject({ x: 12, y: 12, w: 128, h: 128 })
    for (const c of page.containers.filter((x) => x.name !== 'cname'))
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
  it('no persona in the draft: the hero the tile will get after «Hire» (by icon_key); «?» only when there is none', () => {
    const name = (d: typeof draft) => pageFor(s11(d)).images?.[0]?.character?.name
    expect(draft.persona).toBeUndefined()
    expect(name(draft)).toBe('seller')
    expect(name({ ...draft, spec: { ...draft.spec, icon_key: 'generic' } })).toBe('rookie')
  })
  it('an assumed field leaves no «~» on its row', () => {
    const body = get(page, 'body')?.content ?? ''
    expect(body).not.toContain('~')
    expect(body.replace(/\n/g, ' ').startsWith(draft.understood.where)).toBe(true)
  })
  it('even with every field assumed no row carries «~»', () => {
    const all = pageFor(
      s11({ ...draft, assumed: ['scope', 'instruction', 'when_to_call'] as typeof draft.assumed }),
    )
    expect(text(all)).not.toContain('~')
    expect(text(all)).not.toMatch(/~\s*$/m)
  })
  it('trial: an accent line from draft.trial.count; without trial there is no line', () => {
    const t = pageFor(s11({ ...draft, trial: { count: 4 } }))
    expect(get(t, 'lead')).toMatchObject({ content: copy.newAgent.trial(4), brightness: 4 })
    const scanned = pageFor(s11({ ...draft, trial: { count: 4, scanned: 20 } }))
    expect(get(scanned, 'lead')?.content).toBe(copy.newAgent.trial(4, 20))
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
  it('is the v4 message grid: the name line as the title, the backend phrase as the text', () => {
    sane(page)
    expect(page.containers.find((c) => c.name === 'frame')).toBeUndefined()
    expect(page.containers.find((c) => c.name === 'title')?.content).toBe(
      copy.remembered.title('Клиенты'),
    )
    expect(page.containers.find((c) => c.name === 'lines')?.content).toBe(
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
  it('the label under the picture is the agent name, not the character role', () => {
    const p = pageFor({
      ...initialState('idle'),
      screen: 'created',
      hired: { name: 'Клиенты', hero: 'seller' },
    })
    expect(p.containers.find((c) => c.name === 'cname')?.content.trim()).toBe('Клиенты')
    expect(text(p)).not.toContain(copy.characters.seller)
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
