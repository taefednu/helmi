import { describe, expect, it } from 'vitest'
import { validateEvenHubPageContainer, TextContainerProperty } from '@evenrealities/even_hub_sdk'
import type { Card } from '../../api/types'
import { copy } from '../../copy'
import { BUDGET } from '../../lib/budget'
import { seed } from '../../mocks/seed'
import { initialState, type AppState, type Screen } from '../../state/machine'
import { cardScreen } from './card'
import { pageFor, type PageSpec } from './index'
import { levelBar } from './listening'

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
  hdr: 20,
  clock: 5,
  ftr: 60,
  meta: BUDGET.line,
  gist: BUDGET.gist,
  prop: BUDGET.proposal + 2,
  prev: BUDGET.preview,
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
    expect(get(peek, 'hdr')?.content).toBe('Nod  ● live')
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

  it('composite card: one preview line per action, kinds in proposal', () => {
    const p = cardScreen(stateOf('card', [composite], false), NOW)
    const get = (n: string) => p.containers.find((c) => c.name === n)?.content
    expect(get('prop')).toBe('▶ 2 actions: reply, event')
    expect(get('prev')).toBe('reply: Yes, Thursday works\nevent: Pitch review')
    expect(get('meta')).toBe('1/1 · To: Amal · just now')
  })

  it('card age and held hint', () => {
    const c = mk(1, {
      status: 'executing',
      created_at: new Date(NOW.getTime() - 125 * 60_000).toISOString(),
    })
    const p = cardScreen(stateOf('card', [c], false), NOW)
    expect(p.containers.find((x) => x.name === 'meta')?.content).toBe(
      '1/1 · To: Amal · 2 hours ago',
    )
    expect(p.containers.find((x) => x.name === 'hint')?.content).toContain('Sending…')
  })

  it('card without a chat action shows the sender, not a recipient', () => {
    const c = mk(1, {
      actions: [{ kind: 'cal.create_event', title: 'Sync', start: 'x', end: 'y' }],
    })
    const p = cardScreen(stateOf('card', [c], false), NOW)
    expect(p.containers.find((x) => x.name === 'meta')?.content).toBe('1/1 · Amal · 1 minute ago')
  })

  it('card with a photo marks it at the start of the gist within the budget', () => {
    const gist = (c: Card) =>
      cardScreen(stateOf('card', [c], false), NOW).containers.find((x) => x.name === 'gist')
        ?.content
    expect(gist(mk(1, { has_photo: true }))).toBe(`${copy.card.photo}Asks to meet`)
    expect(gist(mk(1))).toBe('Asks to meet')
    const long = gist(mk(1, { has_photo: true, gist: 'x'.repeat(300) })) ?? ''
    expect([...long].length).toBeLessThanOrEqual(BUDGET.gist)
  })

  it('sending: recipient, exact text and the countdown', () => {
    const c = mk(1, { status: 'approved', preview: 'See you at 15:00', undo_ms: 5000 })
    const s = { ...stateOf('sending', [c], false), undoLeftMs: 3200 }
    expect(pageFor(s).containers[0]?.content).toBe(
      'To: Amal\nSee you at 15:00\n\nSending in 4… Tap — undo',
    )
    expect(pageFor({ ...s, undoLeftMs: 0 }).containers[0]?.content).toMatch(/Sending…$/)
    expect(pageFor({ ...s, undoLeftMs: null }).containers[0]?.content).toMatch(/Sending…$/)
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
