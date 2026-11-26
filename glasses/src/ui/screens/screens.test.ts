import { describe, expect, it } from 'vitest'
import { validateEvenHubPageContainer, TextContainerProperty } from '@evenrealities/even_hub_sdk'
import type { Card } from '../../api/types'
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
  'sending',
  'listening',
  'thinking',
  'done',
  'failed',
  'offline',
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
  pos: 12,
  who: BUDGET.line,
  msg: 3 * BUDGET.line,
  reply: 3 * BUDGET.line,
  clock: 5,
  ftr: 60,
  hint: 40,
  main: BUDGET.screen,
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

  it('dim home: time, waiting count, nothing else; brightness 1-2', () => {
    const s = { ...stateOf('idle', [mk(1)], false), nowMs: new Date(2026, 10, 26, 9, 5).getTime() }
    const p = pageFor(s)
    const get = (n: string) => p.containers.find((c) => c.name === n)
    expect(get('clock')?.content).toBe('09:05')
    expect(get('main')?.content).toBe('1 waiting\n▶ Tap — review')
    for (const n of ['hdr', 'hint', 'ftr']) expect(get(n)?.content, n).toBe('')
    for (const n of ['clock', 'main']) expect(get(n)?.brightness, n).toBeLessThanOrEqual(2)
    expect(get('main')?.content).not.toContain('Hold')
  })

  it('dim home: quiet series line, one writer by name, several by count', () => {
    const line = (incoming: number, incoming_from?: string) => {
      const s = stateOf('idle', [], false)
      const p = pageFor({ ...s, status: { ...s.status, incoming, incoming_from } })
      return p.containers.find((c) => c.name === 'incoming')
    }
    expect(line(0)?.content).toBe('')
    expect(line(1, 'Amal')?.content).toBe('Amal is writing…')
    expect(line(1)?.content).toBe('1 incoming')
    expect(line(3, 'Amal')?.content).toBe('3 incoming')
    expect(line(1, 'Amal')?.brightness).toBeLessThanOrEqual(2)
    check(pageFor({ ...stateOf('idle', [], false) }), 'idle with series line')
  })

  it('empty dim home: just 0 waiting', () => {
    const c = pageFor(stateOf('idle', [], false)).containers.find((x) => x.name === 'main')
    expect(c?.content).toBe('0 waiting')
  })

  it('peek shows header, hint and statuses; layout does not change', () => {
    const dim = stateOf('idle', [], false)
    const peek = { ...dim, peekMs: 0 }
    const get = (s: AppState, n: string) => pageFor(s).containers.find((c) => c.name === n)
    expect(get(peek, 'hdr')?.content).toBe('Helmi · all calm')
    expect(get(peek, 'hint')?.content).toBe('Hold — tell the agent')
    expect(get(peek, 'ftr')?.content).toBe('Done: 99999 · Telegram ○ · Calendar ○')
    const geom = (s: AppState) => pageFor(s).containers.map((c) => ({ ...c, content: '' }))
    expect(geom(peek)).toEqual(geom(dim))
    check(pageFor(peek), 'idle peek')
  })

  it('integration down draws ○, ok draws ●', () => {
    const s = { ...stateOf('idle', [], false), peekMs: 0 }
    const ftr = (tg: 'ok' | 'down', cal: 'ok' | 'down') =>
      pageFor({
        ...s,
        status: { ...s.status, integrations: { telegram: tg, calendar: cal, stt: 'ok' } },
      }).containers.find((c) => c.name === 'ftr')?.content
    expect(ftr('down', 'down')).toContain('Telegram ○ · Calendar ○')
    expect(ftr('ok', 'down')).toContain('Telegram ● · Calendar ○')
    expect(ftr('ok', 'ok')).toContain('Telegram ● · Calendar ●')
  })

  it('AI down shows the status phrase on the idle status line, ok does not', () => {
    const s = { ...stateOf('idle', [], false), peekMs: 0 }
    const ftr = (ai: 'ok' | 'down') =>
      pageFor({
        ...s,
        status: { ...s.status, integrations: { ...s.status.integrations, ai } },
      }).containers.find((c) => c.name === 'incoming')?.content
    expect(ftr('down')).toBe('AI not connected')
    expect(ftr('ok')).not.toContain('AI')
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

  it('S2 has the inbox icon at 0,4 and hdr at x=26, one input, images <= 4', () => {
    const p = cardScreen(stateOf('card', [mk(1)], false), NOW)
    expect(p.images).toEqual([
      { id: 7, name: 'icon', x: 0, y: 4, w: 20, h: 20, icon: 'inbox', tone: 'dim' },
    ])
    expect(p.containers.find((x) => x.name === 'hdr')?.x).toBe(26)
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
    expect(at(4).hint).toBe('Tap — send · Swipe — next')
  })

  it('sending: recipient, exact text and the countdown in their own containers', () => {
    const c = mk(1, { status: 'approved', preview: 'See you at 15:00', undo_ms: 5000 })
    const s = { ...stateOf('sending', [c], false), undoLeftMs: 3200 }
    const by = (st: AppState) => Object.fromEntries(pageFor(st).containers.map((x) => [x.name, x]))
    expect(by(s).done?.content).toBe('To: Amal')
    expect(by(s).text?.content).toBe('See you at 15:00')
    expect(by(s).hint?.content).toBe('Sending in 4… Tap — undo')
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
    expect(by.done?.content).toBe('To: Amal · 1/3')
    expect(by.hint?.content).toBe('Sending in 4… Tap — undo')
    const t = by.text
    expect(t && t.y + t.h).toBeLessThanOrEqual(by.hint?.y ?? 0)
    expect(t?.content.split('\n').length).toBeLessThanOrEqual(7)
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
      expect(by.hint?.content).toBe('Sending in 4… Tap — undo')
      expect(by.hint?.capture).toBe(true)
      expect(by.done?.content).toBe(`To: Amal · ${i + 1}/${total}`)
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
