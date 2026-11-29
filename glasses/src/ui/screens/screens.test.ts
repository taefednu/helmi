import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { validateEvenHubPageContainer, TextContainerProperty } from '@evenrealities/even_hub_sdk'
import type { Card } from '../../api/types'
import { getLang, setLang } from '../../copy'
import { BUDGET } from '../../lib/budget'
import { seed } from '../../mocks/seed'
import { initialState, replyKeyOf, type AppState, type Screen } from '../../state/machine'
import { cardScreen } from './card'
import { pageFor, type PageSpec } from './index'
import { levelBar } from './listening'
import { SEND_LINES, replyPages, showPage } from '../reply'
import { fitPage, overflows } from '../fit'

const seg = new Intl.Segmenter()
const len = (s: string) => Array.from(seg.segment(s)).length
const long = (n: number) => 'Oʻzbek 😀 مرحبا '.repeat(n)
const banned = /[✓✕ʻ]/

const SCREENS: Screen[] = [
  'pairing',
  'idle',
  'card',
  'people',
  'sending',
  'listening',
  'thinking',
  'done',
  'failed',
  'offline',
  'more',
  'undone',
  'receipt',
]

const NOW = new Date('2026-11-26T15:05:00+05:00')
const base = seed(NOW).queue
const mk = (i: number, over: Partial<Card> = {}): Card => ({
  id: `c${i}`,
  version: 1,
  status: 'pending',
  created_at: new Date(NOW.getTime() - i * 60_000).toISOString(),
  source: 'incoming',
  from: 'Sam',
  gist: 'Asks to meet',
  proposal: 'Reply',
  preview: 'Sure',
  actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Sam', text: 'Sure' }],
  ...over,
})
const nasty = mk(0, {
  from: long(30),
  gist: long(30),
  proposal: long(30),
  preview: long(30) + '\n\n\n\n' + long(5),
  actions: [
    { kind: 'tg.send_message', chat_id: '1', chat_title: long(9), text: long(30) },
    {
      kind: 'tg.send_link',
      chat_id: '1',
      chat_title: 'x',
      url: 'https://e.com/' + 'a'.repeat(300),
    },
    { kind: 'cal.create_event', title: long(30), start: 'x', end: 'y' },
    { kind: 'reminder.create', text: long(30), at: 'z' },
  ],
})
const composite = mk(0, {
  proposal: 'Reply + event',
  actions: [
    { kind: 'tg.send_message', chat_id: '1', chat_title: 'Sam', text: 'Yes, Thursday works' },
    { kind: 'cal.create_event', title: 'Pitch review', start: 'x', end: 'y' },
  ],
})

const QUEUES: Record<string, Card[]> = {
  empty: [],
  one: [mk(1)],
  fifty: Array.from({ length: 50 }, (_, i) => mk(i)),
  nasty: [nasty],
  composite: [composite],
  seed: base,
}

function stateOf(screen: Screen, queue: Card[], paused: boolean): AppState {
  const s = initialState('idle')
  return {
    ...s,
    screen,
    queue,
    cardId: queue[0]?.id ?? null,
    index: 0,
    steps: [long(3), long(3), long(3), long(3)],
    slow: true,
    level: 1,
    listening: { via: 'menu', purpose: 'command', returnTo: 'idle' },
    doneSummary: [long(3), long(3), long(3), long(3)],
    failureText: long(10),
    offlinePrev: 'idle',
    pairing: { code: long(5), url: 'https://' + 'a'.repeat(300) },
    status: { ...s.status, agent: paused ? 'paused' : 'live', done_today: 99999 },
  }
}

/** Бюджеты по имени контейнера (графемы): строка + запас на служебные знаки шаблонов. */
const LIMITS: Record<string, number> = {
  hdr: 48, // колонка 408 px: «ПЕРСОНАЖ · агент · время · 1/3»
  time: 5,
  cnt: 8,
  toast: 60,
  title: BUDGET.line,
  lines: 7 * BUDGET.line, // список на всю ширину колонки: до 7 строк
  rule: 60,
  t1: BUDGET.line,
  t2: BUDGET.line,
  t3: BUDGET.line,
  t4: BUDGET.line,
  list: 6 * BUDGET.line,
  text: 6 * BUDGET.line,
  pos: 12,
  who: BUDGET.line,
  who1: BUDGET.line,
  who2: BUDGET.line,
  who3: BUDGET.line,
  who4: BUDGET.line,
  who5: BUDGET.line,
  msg: 5 * BUDGET.line, // грубый предел по графемам; настоящий — overflows() по ширине шрифта ниже
  reply: 4 * BUDGET.line, // 3 строки колонки латиницей ≈ 174 знака; настоящий предел — overflows()
  clock: 5,
  ftr: 60,
  hint: 40,
  acts: 40,
  cname: 16,
  sel: 24,
  rest: 48,
  note: 40,
  trn: 40,
  guess: 60,
  lead: 3 * BUDGET.line,
  body: 6 * BUDGET.line,
  main: BUDGET.screen,
  ask: BUDGET.screen,
  code: BUDGET.code * 2 + 2,
}

function check(p: PageSpec, label: string) {
  const cs = p.containers
  // Окно отмены показывает ответ целиком (spec-v2 §0.3): бюджет 400 к нему не применяется.
  const full = label.startsWith('sending')
  expect(cs.length, label).toBeLessThanOrEqual(8)
  expect(cs.filter((c) => c.capture).length, label).toBe(1)
  expect(new Set(cs.map((c) => c.id)).size, label).toBe(cs.length)
  expect(new Set(cs.map((c) => c.name)).size, label).toBe(cs.length)
  for (const c of cs) {
    expect(
      c.x >= 0 && c.y >= 0 && c.x + c.w <= 576 && c.y + c.h <= 288,
      `${label} ${c.name} bounds`,
    ).toBe(true)
    expect(c.name.length).toBeLessThanOrEqual(16)
    expect(c.content, `${label} ${c.name}`).not.toMatch(banned)
    if (!full) expect(overflows(c), `${label} ${c.name} scrolls`).toBe(false)
    expect(len(c.content), `${label} ${c.name} budget`).toBeLessThanOrEqual(
      full
        ? Infinity
        : c.name === 'hdr' && !label.startsWith('card')
          ? BUDGET.header
          : (LIMITS[c.name] ?? 0),
    )
  }
  for (const [i, a] of cs.entries())
    for (const b of cs.slice(i + 1))
      expect(
        // Блоки сетки перекрываются полями (27·n + 8 на шаге 27): сравниваем области текста без padding.
        a.x + a.padding < b.x + b.w - b.padding &&
          b.x + b.padding < a.x + a.w - a.padding &&
          a.y + a.padding < b.y + b.h - b.padding &&
          b.y + b.padding < a.y + a.h - a.padding,
        `${label} ${a.name}/${b.name} overlap`,
      ).toBe(false)
  // S2' переносит по ширине шрифта: 7 строк колонки латиницей ≈ 58 знаков — до ~450 на предельной карточке
  // (решение 27.11, night-decisions: бюджет экрана — по строкам, а не по знакам).
  expect(len(cs.map((c) => c.content).join('\n')), `${label} page`).toBeLessThanOrEqual(
    full ? Infinity : label.startsWith('card') ? 460 : BUDGET.screen,
  )
  const sdk = validateEvenHubPageContainer({
    textObject: cs.map(
      (c) => new TextContainerProperty({ containerID: c.id, textColor: c.brightness }),
    ),
  })
  expect(sdk.valid, label).toBe(true)
}

describe('screens', () => {
  for (const screen of SCREENS)
    for (const [qn, queue] of Object.entries(QUEUES))
      for (const paused of [false, true])
        it(`${screen} / ${qn} / ${paused ? 'paused' : 'live'}`, () => {
          const s = stateOf(screen, queue, paused)
          check(pageFor(s), `${screen}/${qn}`)
          // offline поверх каждого экрана
          check(
            pageFor({
              ...s,
              screen: 'offline',
              offlinePrev: screen === 'offline' ? 'idle' : screen,
            }),
            `offline over ${screen}`,
          )
        })

  const by = (p: PageSpec, n: string) => p.containers.find((x) => x.name === n)?.content

  it('group card: the chat is named once, no «To: <same chat>»', () => {
    const c = mk(1, {
      from: 'Dev chat (group)',
      incoming: 'ok?',
      actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Dev chat', text: 'ok' }],
    })
    expect(by(cardScreen(stateOf('card', [c], false), NOW), 'msg')).toBe('Dev chat (group): ok?')
  })

  it('composite card: one reply line per action, position in the header', () => {
    const p = cardScreen(stateOf('card', [composite], false), NOW)
    expect(by(p, 'reply')).toBe('Message: Yes, Thursday works\nMeeting: Pitch review')
    expect(by(p, 'hdr')).toBe('Inbox · just now')
    expect(p.containers.some((c) => c.name === 'prop')).toBe(false)
  })

  it('composite card lines carry a human label in both languages, never «reply:» or «event:»', () => {
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      const line = by(cardScreen(stateOf('card', [composite], false), NOW), 'reply')
      expect(line, lang).not.toMatch(/\b(reply|event):/)
      expect(line, lang).toMatch(/^\p{Lu}/u)
    }
    setLang('en')
  })

  it('card age in the header and held hint', () => {
    const c = mk(1, {
      status: 'executing',
      created_at: new Date(NOW.getTime() - 125 * 60_000).toISOString(),
    })
    const p = cardScreen(stateOf('card', [c], false), NOW)
    expect(by(p, 'hdr')).toBe('Inbox · 2 hours ago')
    expect(by(p, 'hint')).toContain('Sending…')
  })

  it('the header reads «agent · age»; the position sits apart at the right edge, only with several cards', () => {
    const one = cardScreen(stateOf('card', [mk(1)], false), NOW)
    expect(by(one, 'hdr')).toBe('Inbox · 1 minute ago')
    const two = cardScreen(stateOf('card', [mk(1), mk(2)], false), NOW)
    expect(by(two, 'hdr')).toBe('Inbox · 1 minute ago')
    expect(by(one, 'pos')).toBeUndefined()
    expect(by(two, 'pos')?.trim()).toBe('1/2')
    expect(by(one, 'cname')?.trim()).toBe('Postman')
  })

  it("S2': character 128×128 at (12, 12), name under it, the whole column right of x=156, one input, images <= 4", () => {
    const p = cardScreen(stateOf('card', [mk(1)], false), NOW)
    expect(p.images).toEqual([
      {
        id: 30,
        name: 'char',
        x: 12,
        y: 12,
        w: 128,
        h: 128,
        character: { name: 'postman', frame: 'idle', size: 128 },
        tone: 'bright',
      },
    ])
    expect(p.containers.filter((x) => x.capture)).toHaveLength(1)
  })

  it('who: sender; recipient only when it differs; photo mark (in the first line of the incoming)', () => {
    const who = (c: Card) => by(cardScreen(stateOf('card', [c], false), NOW), 'msg') ?? ''
    expect(who(mk(1))).toMatch(/^Sam: /)
    expect(who(mk(1, { from: 'Igor' }))).toMatch(/^Igor · To: Sam: /)
    expect(who(mk(1, { has_photo: true }))).toMatch(/^Sam · photo: /)
    expect(who(mk(1, { has_voice: true }))).toMatch(/^Sam · voice: /)
    const cal = mk(1, {
      actions: [{ kind: 'cal.create_event', title: 'Sync', start: 'x', end: 'y' }],
    })
    expect(who(cal)).toMatch(/^Sam: /)
  })

  it('msg: sender, then the incoming text whole when it fits, gist when the text is gone', () => {
    const msg = (c: Card) => by(cardScreen(stateOf('card', [c], false), NOW), 'msg')
    expect(msg(mk(1, { incoming: 'Can we meet?' }))).toBe('Sam: Can we meet?')
    expect(msg(mk(1))).toBe('Sam: Asks to meet')
  })

  it('msg: a long incoming is cut with «… N more lines»; «Show whole» reads it page by page', () => {
    const text = Array.from({ length: 10 }, (_, i) => `line ${i + 1}`).join('\n')
    const c = mk(1, { incoming: text })
    const compact = cardScreen(stateOf('card', [c], false), NOW)
    expect(by(compact, 'msg')).toMatch(/… \d+ more lines$/)
    const at = (step: number) => {
      const st = {
        ...stateOf('card', [c], false),
        replyKey: replyKeyOf(c),
        replyPage: step,
        full: true,
      }
      const p = cardScreen(st, NOW)
      return { msg: by(p, 'msg'), hint: by(p, 'hint') }
    }
    expect(at(0).msg).toBe('line 1\nline 2\n… 8 more lines')
    expect(at(0).hint).toBe('Swipe — read on · 1/5')
    expect(at(1).msg).toBe('line 3\nline 4\n… 6 more lines')
    expect(at(3).msg).toBe('line 7\nline 8\n… 2 more lines')
    expect(at(4).msg).toBe('line 9\nline 10')
    expect(at(4).hint).toBe('Tap — send · Double tap — back')
  })

  it('sending: recipient, exact text and the countdown in their own containers', () => {
    const c = mk(1, { status: 'approved', preview: 'See you at 15:00', undo_ms: 5000 })
    const s = { ...stateOf('sending', [c], false), undoLeftMs: 3200 }
    const by = (st: AppState) => Object.fromEntries(pageFor(st).containers.map((x) => [x.name, x]))
    expect(by(s).hdr).toMatchObject({ content: 'Inbox', brightness: 2 })
    expect(by(s).lines?.padding).toBeGreaterThan(1) // отступ текста, как у S7
    expect(by({ ...s, origin: 'item', agentId: 'errands' }).hdr?.content).toBe('Errands')
    expect(by(s).title?.content).toBe('■ Sent: Sam')
    expect(by(s).lines?.content).toBe('See you at 15:00')
    expect(by(s).hint?.content).toBe('Tap — undo · 4')
    expect(by({ ...s, undoLeftMs: 1000 }).hint?.content).toBe('Sending… 1') // F4-1: счёт до 1, отмены уже нет
    expect(by({ ...s, undoLeftMs: 0 }).hint?.content).toBe('Sending…')
    expect(by({ ...s, undoLeftMs: null }).hint?.content).toBe('Sending…')
  })

  it('sending: a 600-char reply keeps recipient and countdown visible and under the rebuild limit', () => {
    const preview = Array.from({ length: 100 }, (_, i) => `word${i}`)
      .join(' ')
      .slice(0, 600)
    const c = mk(1, { status: 'approved', preview, undo_ms: 5000 })
    const p = pageFor({ ...stateOf('sending', [c], false), undoLeftMs: 3200 })
    const by = Object.fromEntries(p.containers.map((x) => [x.name, x]))
    expect(by.title?.content).toBe('■ Sent: Sam · 1/2') // 600 знаков латиницы по ширине шрифта — 2 страницы по 6 строк
    expect(by.hint?.content).toBe('Tap — undo · 4')
    const t = by.lines
    expect(t && t.y + t.h).toBeLessThanOrEqual(by.hint?.y ?? 0)
    expect(t?.content.split('\n').length).toBeLessThanOrEqual(SEND_LINES)
    expect(p.containers.map((x) => x.content).join('').length).toBeLessThan(1000)
  })

  it('sending: a long reply is paged in full, countdown and recipient on every page', () => {
    const preview = Array.from({ length: 100 }, (_, i) => `word${i}`)
      .join(' ')
      .slice(0, 600)
    const c = mk(1, { status: 'approved', preview, undo_ms: 5000 })
    const st = { ...stateOf('sending', [c], false), undoLeftMs: 3200 }
    const total = replyPages(c, SEND_LINES).length
    expect(total).toBeGreaterThan(1)
    const parts: string[] = []
    for (let i = 0; i < total; i++) {
      const by = Object.fromEntries(
        pageFor({ ...st, replyKey: replyKeyOf(c), replyPage: i }).containers.map((x) => [
          x.name,
          x,
        ]),
      )
      expect(by.hint?.content).toBe('Tap — undo · 4')
      expect(by.hint?.capture).toBe(true)
      expect(by.title?.content).toBe(`■ Sent: Sam · ${i + 1}/${total}`)
      parts.push(by.lines?.content ?? '')
    }
    expect(parts.join('\n')).toBe(replyPages(c, SEND_LINES).map(showPage).join('\n'))
    expect(parts.join(' ').split(/\s+/).join(' ')).toBe(preview)
  })

  it('menu only where it makes sense, listening level grows', () => {
    expect(pageFor(stateOf('idle', [], false)).menu).toBe(true)
    expect(pageFor(stateOf('card', [mk(1)], false)).menu).toBe(true)
    expect(pageFor(stateOf('listening', [], false)).menu).toBe(false)
    expect(levelBar(0)).toBe('▁')
    expect(levelBar(1)).toBe('▁▂▃▅▆')
  })

  it('listening level uses a perceptual curve: quiet speech is visible', () => {
    expect(levelBar(0)).toBe('▁')
    expect(levelBar(0.02).length).toBeGreaterThanOrEqual(2)
    expect(levelBar(0.05).length).toBeGreaterThanOrEqual(3)
    expect(levelBar(0.15).length).toBeGreaterThanOrEqual(4)
    expect(levelBar(0.3)).toBe('▁▂▃▅▆')
  })

  it('thinking shows at most 3 steps and the slow hint', () => {
    const p = pageFor(stateOf('thinking', [], false))
    const by = Object.fromEntries(p.containers.map((x) => [x.name, x]))
    expect(by.lines?.content.split('\n').length).toBe(4) // 3 шага и «всё ещё думаю»; заголовок — отдельно
  })

  it('failed with empty reason falls back', () => {
    const p = pageFor({ ...stateOf('failed', [], false), failureText: '' })
    expect(p.containers.find((x) => x.name === 'title')?.content).toBe('Failed')
    expect(p.containers.find((x) => x.name === 'lines')?.content).toBe('Failed, try again')
  })
})

describe('pseudo-locale xx (+40 %, [!!…!!]): nothing overflows its container', () => {
  const before = getLang()
  beforeAll(() => setLang('xx'))
  afterAll(() => setLang(before))
  /**
   * Однострочная «обвязка» (шапка, подсказка, подвал, счётчик): её тексты уже занимают 30–40 из 46 знаков,
   * +40 % не помещаются по построению. Это не ошибка кода, а предел сетки: ux-auditor смотрит их в ru
   * (там слова на ~20 % длиннее en), здесь не проверяем. Всё остальное — тело экранов — обязано влезать.
   */
  const CHROME = new Set([
    'hdr',
    'ftr',
    'hint',
    'acts',
    'pos',
    'time',
    'cnt',
    'toast',
    'clock',
    'cname',
    'sel',
    'rest',
  ])
  for (const screen of SCREENS)
    for (const qn of ['empty', 'one', 'seed'])
      it(`${screen} / ${qn}`, () => {
        const s = stateOf(screen, QUEUES[qn] ?? [], false)
        s.pairing = { code: '123456', url: 'https://helmi.example/pair' }
        s.steps = ['Reading the chat', 'Writing a reply']
        s.doneSummary = ['Sent']
        s.failureText = 'Not sent'
        const p = pageFor(s)
        expect(p.containers.length).toBeLessThanOrEqual(8)
        expect((p.images ?? []).length).toBeLessThanOrEqual(4)
        // Тело экранов — по замеру шрифта; после общего guard (render) не прокручивается ничего, включая обвязку.
        for (const c of p.containers.filter((x) => !CHROME.has(x.name)))
          expect(overflows(c), `xx ${screen}/${qn} ${c.name}: ${c.content}`).toBe(false)
        for (const c of fitPage(p).containers)
          expect(overflows(c), `xx guard ${screen}/${qn} ${c.name}`).toBe(false)
      })
})
