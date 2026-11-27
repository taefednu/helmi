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
  from: 'Amal',
  gist: 'Asks to meet',
  proposal: 'Reply',
  preview: 'Sure',
  actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Amal', text: 'Sure' }],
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
    { kind: 'tg.send_message', chat_id: '1', chat_title: 'Amal', text: 'Yes, Thursday works' },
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
  hdr: BUDGET.header,
  time: 5,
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
  msg: 3 * BUDGET.line,
  reply: 3 * BUDGET.line,
  clock: 5,
  ftr: 60,
  hint: 40,
  acts: 40,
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
    expect(len(c.content), `${label} ${c.name} budget`).toBeLessThanOrEqual(
      full ? Infinity : (LIMITS[c.name] ?? 0),
    )
  }
  for (const [i, a] of cs.entries())
    for (const b of cs.slice(i + 1))
      expect(
        a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h,
        `${label} ${a.name}/${b.name} overlap`,
      ).toBe(false)
  expect(len(cs.map((c) => c.content).join('\n')), `${label} page`).toBeLessThanOrEqual(
    full ? Infinity : BUDGET.screen,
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

  it('group card: the chat is named once, no «To: <same chat>»', () => {
    const c = mk(1, {
      from: 'Dev chat (group)',
      actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Dev chat', text: 'ok' }],
    })
    const who = cardScreen(stateOf('card', [c], false), NOW).containers.find(
      (x) => x.name === 'who',
    )
    expect(who?.content).toBe('Dev chat (group)')
  })

  it('composite card: one reply line per action, no proposal line', () => {
    const p = cardScreen(stateOf('card', [composite], false), NOW)
    const get = (n: string) => p.containers.find((c) => c.name === n)?.content
    expect(get('reply')).toBe('reply: Yes, Thursday works\nevent: Pitch review')
    expect(get('pos')).toBe('1 of 1')
    expect(p.containers.some((c) => c.name === 'prop')).toBe(false)
  })

  it('card age in the header and held hint', () => {
    const c = mk(1, {
      status: 'executing',
      created_at: new Date(NOW.getTime() - 125 * 60_000).toISOString(),
    })
    const p = cardScreen(stateOf('card', [c], false), NOW)
    expect(p.containers.find((x) => x.name === 'hdr')?.content).toBe('Inbox · 2 hours ago')
    expect(p.containers.find((x) => x.name === 'hint')?.content).toContain('Sending…')
  })

  it("S2': the agent's character 128×128 on the left, the text column to its right, one input, images <= 4", () => {
    const p = cardScreen(stateOf('card', [mk(1)], false), NOW)
    expect(p.images).toEqual([
      {
        id: 7,
        name: 'char',
        x: 4,
        y: 32,
        w: 128,
        h: 128,
        character: { name: 'postman', frame: 'idle', size: 128 },
        tone: 'bright',
      },
    ])
    const img = p.images?.[0]
    for (const n of ['hdr', 'who', 'msg', 'reply'])
      expect(p.containers.find((x) => x.name === n)?.x, n).toBeGreaterThanOrEqual(
        (img?.x ?? 0) + (img?.w ?? 0),
      )
    expect(p.containers.filter((x) => x.capture)).toHaveLength(1)
  })

  it('who: sender; recipient only when it differs; photo mark', () => {
    const who = (c: Card) =>
      cardScreen(stateOf('card', [c], false), NOW).containers.find((x) => x.name === 'who')?.content
    expect(who(mk(1))).toBe('Amal')
    expect(who(mk(1, { from: 'Igor' }))).toBe('Igor · To: Amal')
    expect(who(mk(1, { has_photo: true }))).toBe('Amal · photo')
    expect(who(mk(1, { has_voice: true }))).toBe('Amal · voice')
    const cal = mk(1, {
      actions: [{ kind: 'cal.create_event', title: 'Sync', start: 'x', end: 'y' }],
    })
    expect(who(cal)).toBe('Amal')
  })

  it('msg: incoming text whole when it fits, gist when the text is gone', () => {
    const msg = (c: Card) =>
      cardScreen(stateOf('card', [c], false), NOW).containers.find((x) => x.name === 'msg')?.content
    expect(msg(mk(1, { incoming: 'Can we meet?\nThursday 3 pm' }))).toBe(
      'Can we meet?\nThursday 3 pm',
    )
    expect(msg(mk(1))).toBe('Asks to meet')
  })

  it('msg: long incoming shows the start and «… N more lines», swipe reads on', () => {
    const text = Array.from({ length: 10 }, (_, i) => `line ${i + 1}`).join('\n')
    const c = mk(1, { incoming: text })
    const at = (step: number) => {
      const st = {
        ...stateOf('card', [c], false),
        replyKey: replyKeyOf(c),
        replyPage: step,
      }
      const p = cardScreen(st, NOW)
      const get = (n: string) => p.containers.find((x) => x.name === n)?.content
      return { msg: get('msg'), hint: get('hint') }
    }
    expect(at(0).msg).toBe('line 1\nline 2\n… 8 more lines')
    expect(at(0).hint).toBe('Swipe — read on · 1/5')
    expect(at(1).msg).toBe('line 3\nline 4\n… 6 more lines')
    expect(at(3).msg).toBe('line 7\nline 8\n… 2 more lines')
    expect(at(4).msg).toBe('line 9\nline 10')
    expect(at(4).hint).toBe('Swipe — choose · Tap — do it')
  })

  it('sending: recipient, exact text and the countdown in their own containers', () => {
    const c = mk(1, { status: 'approved', preview: 'See you at 15:00', undo_ms: 5000 })
    const s = { ...stateOf('sending', [c], false), undoLeftMs: 3200 }
    const by = (st: AppState) => Object.fromEntries(pageFor(st).containers.map((x) => [x.name, x]))
    expect(by(s).where).toMatchObject({ content: 'Inbox', brightness: 2 })
    expect(by(s).text?.padding).toBeGreaterThan(1) // отступ текста, как у S7
    expect(by({ ...s, origin: 'item', agentId: 'errands' }).where?.content).toBe('Errands')
    expect(by(s).done?.content).toBe('■ Sent: Amal')
    expect(by(s).text?.content).toBe('See you at 15:00')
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
    expect(by.done?.content).toBe('■ Sent: Amal · 1/3')
    expect(by.hint?.content).toBe('Tap — undo · 4')
    const t = by.text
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
      expect(by.done?.content).toBe(`■ Sent: Amal · ${i + 1}/${total}`)
      parts.push(by.text?.content ?? '')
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
    const c = pageFor(stateOf('thinking', [], false)).containers[0]
    expect(c?.content.split('\n').length).toBe(5)
  })

  it('failed with empty reason falls back', () => {
    const c = pageFor({ ...stateOf('failed', [], false), failureText: '' }).containers[0]
    expect(c?.content).toBe('Failed\nSomething went wrong')
  })
})

describe('pseudo-locale xx (+40 %, [!!…!!]): nothing overflows its container', () => {
  const before = getLang()
  beforeAll(() => setLang('xx'))
  afterAll(() => setLang(before))
  const CHAR_PX = 12.3 // BUDGET.line = 46 символов в контейнере 576 px
  const LINE_PX = 27 // высота строки (ui/screens/idle.ts: «строка ~27 px»)
  /** Сколько строк займёт текст после переноса по ширине контейнера. */
  const rows = (c: PageSpec['containers'][number]): number => {
    const perLine = Math.floor((c.w - 2 * c.padding) / CHAR_PX)
    return c.content.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(len(l) / perLine)), 0)
  }
  /**
   * Однострочная «обвязка» (шапка, подсказка, подвал, счётчик): её тексты уже занимают 30–40 из 46 знаков,
   * +40 % не помещаются по построению. Это не ошибка кода, а предел сетки: ux-auditor смотрит их в ru
   * (там слова на ~20 % длиннее en), здесь не проверяем. Всё остальное — тело экранов — обязано влезать.
   */
  const CHROME = new Set(['hdr', 'ftr', 'hint', 'acts', 'pos', 'time', 'clock'])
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
        for (const c of p.containers.filter((x) => !CHROME.has(x.name)))
          expect(
            rows(c) * LINE_PX,
            `xx ${screen}/${qn} ${c.name}: ${c.content}`,
          ).toBeLessThanOrEqual(c.h - 2 * c.padding + 4)
      })
})
