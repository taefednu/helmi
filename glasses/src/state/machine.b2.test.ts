import { describe, expect, it } from 'vitest'
import type { Card, ServerEvent, Status } from '../api/types'
import { createMockApi } from '../api/mock'
import { TIMERS, EXIT_GUARD_MS } from '../config'
import { copy, dictOf, pseudo, setLang } from '../copy'
import { menuItems } from '../ui/menu'
import { pageFor } from '../ui/screens'
import type { AppEvent, Effect, MenuAction } from './events'
import { type AppState, initialState, reduce, visibleCards } from './machine'

const card = (id: string): Card => ({
  id,
  version: 1,
  status: 'pending',
  created_at: '2026-11-26T10:00:00Z',
  source: 'incoming',
  from: `Sender ${id}`,
  gist: 'gist',
  proposal: 'proposal',
  preview: 'preview',
  actions: [],
})
const status = (over: Partial<Status> = {}): Status => ({
  agent: 'live',
  mode: 'mock',
  waiting: 0,
  done_today: 0,
  incoming: 0,
  integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
  ...over,
})
const srv = (event: ServerEvent): AppEvent => ({ kind: 'server', event })
const g = (gesture: 'tap' | 'double_tap' | 'long_press'): AppEvent => ({ kind: 'gesture', gesture })
const menu = (action: MenuAction): AppEvent => ({ kind: 'menu', action })

function run(s: AppState, ...events: AppEvent[]): { s: AppState; fx: Effect[] } {
  const fx: Effect[] = []
  let cur = s
  for (const e of events) {
    const r = reduce(structuredClone(cur), e)
    fx.push(...r.effects)
    cur = r.state
  }
  return { s: cur, fx }
}
const onCards = (n: number): AppState =>
  run(
    initialState(),
    srv({
      type: 'hello',
      payload: {
        recent: [],
        now: '2026-11-25T05:00:00Z',
        status: status(),
        queue: Array.from({ length: n }, (_, i) => card(String(i + 1))),
      },
    }),
    g('tap'),
  ).s
const text = (s: AppState): string =>
  pageFor(s)
    .containers.filter((c) => c.name !== 'hdr' && c.name !== 'time')
    .map((c) => c.content)
    .join('\n')

describe('F27: «Stop reading chat» from the card menu', () => {
  it('is in the Inbox card menu', () => {
    expect(menuItems(onCards(1)).map((i) => i.itemName)).toContain(copy.menu.stopReading)
    expect(menuItems(initialState()).map((i) => i.itemName)).not.toContain(copy.menu.stopReading)
  })
  it('sends chat.stop_reading, the card leaves, a toast shows, then the next card', () => {
    const r = run(onCards(2), menu('stop_reading'))
    expect(r.fx).toContainEqual({ kind: 'stop_reading', cardId: '1' })
    expect(r.s.screen).toBe('stopped')
    expect(text(r.s)).toBe(copy.stopped)
    expect(visibleCards(r.s).map((c) => c.id)).toEqual(['2'])
    const back = run(r.s, { kind: 'tick', elapsedMs: TIMERS.toastMs })
    expect(back.s).toMatchObject({ screen: 'card', cardId: '2' })
  })
  it('does nothing outside an Inbox card', () => {
    expect(run(initialState(), menu('stop_reading'))).toMatchObject({ fx: [] })
  })
  it('mock client answers with card.update skipped (the card is closed)', async () => {
    const api = createMockApi()
    const seen: ServerEvent[] = []
    api.connect(
      (e) => seen.push(e),
      () => undefined,
    )
    const hello = seen.find((e) => e.type === 'hello')
    const first = hello?.type === 'hello' ? hello.payload.queue[0] : undefined
    expect(first).toBeDefined()
    await api.stopReading(first?.id ?? '')
    expect(seen.at(-1)).toMatchObject({
      type: 'card.update',
      payload: { id: first?.id, status: 'skipped' },
    })
  })
})

describe('F25 S21: status.agent = resting', () => {
  const resting = (): AppState =>
    run(initialState(), srv({ type: 'status', payload: status({ agent: 'resting' }) })).s
  it('shows «Helmi is resting until tomorrow» instead of the home screen', () => {
    expect(text(resting())).toContain(copy.resting.now)
    expect(text(resting())).toContain(copy.resting.bot)
    expect(text(initialState())).not.toContain(copy.resting.now)
  })
  it('only double tap works: no review, no voice', () => {
    const s = { ...resting(), exitGuardMs: EXIT_GUARD_MS }
    expect(run(s, g('tap'), g('long_press')).s.screen).toBe('idle')
    expect(run(s, g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
  })
  it('comes back when the status is live again', () => {
    const s = run(resting(), srv({ type: 'status', payload: status() })).s
    expect(text(s)).not.toContain(copy.resting.now)
  })
  it('privacy.changed is accepted and changes nothing', () => {
    const s = initialState()
    expect(run(s, srv({ type: 'privacy.changed', payload: { mode: 'all' } })).s).toEqual(s)
  })
})

describe('S20 pairing', () => {
  it('asks for the code and shows six spaced digits, nothing else', () => {
    const s = { ...initialState('pairing'), pairing: { code: '482917', url: 'https://x.test/p' } }
    const t = text(s)
    expect(t).toContain(copy.pairing.ask)
    expect(t).toContain('4 8 2 9 1 7')
    expect(t).not.toContain('x.test')
  })
})

describe('S4 hint and pseudo-locale', () => {
  it('S4 hint follows glasses-ux-v2: tap opens, tap and hold switches the mode', () => {
    expect(dictOf('en').people.hint).toBe('Tap — open · Tap and hold — mode')
    expect(dictOf('ru').people.hint).toBe('Тап — открыть · Тап с удержанием — режим')
  })
  it('xx wraps and lengthens phrases by 40 %, keeps clock and data', () => {
    expect(pseudo('Tap — open')).toBe('[!!Tap — open~~~~!!]')
    const xx = dictOf('xx')
    expect(xx.pairing.ask).toBe(pseudo(dictOf('en').pairing.ask))
    expect(xx.idle.clock(new Date(0))).toBe(dictOf('en').idle.clock(new Date(0)))
    expect(xx.card.meta(1, 2, 'Sam', '1m')).toBe(dictOf('en').card.meta(1, 2, 'Sam', '1m'))
    setLang('xx')
    expect(copy.idle.moreTitle).toMatch(/^\[!!.*!!\]$/)
    setLang('en')
  })
})
