import { describe, expect, it } from 'vitest'
import type { Card, ServerEvent, Status } from '../api/types'
import type { AppEvent, Effect, MenuAction } from './events'
import {
  APPROVE_GUARD_MS,
  EXIT_GUARD_MS,
  MENU_BACKGROUND_GRACE_MS,
  TIMERS,
  UNDO_RESERVE_MS,
} from '../config'
import { copy } from '../copy'
import { SEND_LINES, readPages, replyPages, replyShownPages } from '../ui/reply'
import { pageFor } from '../ui/screens'
import {
  type AppState,
  actsOf,
  currentCard,
  fullOpen,
  initialState,
  peopleOf,
  reduce,
  replyPageOf,
  snapshotOf,
  visibleCards,
  waitingCount,
} from './machine'

type Gesture = Extract<AppEvent, { kind: 'gesture' }>['gesture']

const HELLO = { recent: [], now: '2026-11-25T05:00:00Z' }
const card = (id: string, over: Partial<Card> = {}): Card => ({
  id,
  version: 1,
  status: 'pending',
  created_at: `2026-11-26T10:${id.padStart(2, '0').slice(-2)}:00Z`,
  source: 'incoming',
  from: `Sender ${id}`,
  gist: 'gist',
  proposal: 'proposal',
  preview: 'preview',
  actions: [],
  ...over,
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
const g = (gesture: Gesture): AppEvent => ({ kind: 'gesture', gesture })
const menu = (action: MenuAction): AppEvent => ({ kind: 'menu', action })
const tick = (elapsedMs: number): AppEvent => ({ kind: 'tick', elapsedMs })

/** Прогоняет события, копит эффекты. Состояние замораживается: редьюсер не мутирует. */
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
const withQueue = (n: number, base = initialState()): AppState =>
  run(
    base,
    srv({
      type: 'hello',
      payload: {
        ...HELLO,
        status: status(),
        queue: Array.from({ length: n }, (_, i) => card(String(i + 1))),
      },
    }),
  ).s
const open = (n: number): AppState => run(withQueue(n), g('tap')).s
/** S2' (glasses-ux-v3 §0.3): рамка на первом из 3 действий; три свайпа вниз проходят меню и выходят к следующей карточке. */
const NEXT = [g('swipe_down'), g('swipe_down'), g('swipe_down')]
/** Два свайпа — рамка на «Позже», тап — выполнить: карточка уходит с решением skip. */
const LATER = [g('swipe_down'), g('swipe_down'), g('tap')]
const ids = (s: AppState): string[] => visibleCards(s).map((c) => c.id)

describe('idle home', () => {
  it('tap with an empty queue opens the Inbox list S6 (no peek any more)', () => {
    const a = run(initialState(), g('tap'))
    expect(a.s).toMatchObject({ screen: 'agent', agentId: 'inbox' })
  })

  it('tap with pending cards still opens the review', () => {
    const s = run(initialState(), srv({ type: 'card.new', payload: card('a') })).s
    expect(run(s, g('tap')).s.screen).toBe('card')
  })

  it('double tap closes and long press records', () => {
    const a = initialState()
    expect(run(a, g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
    expect(run(a, g('long_press')).s.screen).toBe('listening')
  })
})

describe('initial and idle', () => {
  it('starts on idle (mock) or pairing, empty queue counts 0', () => {
    expect(initialState().screen).toBe('idle')
    expect(initialState('pairing').screen).toBe('pairing')
    expect(waitingCount(initialState())).toBe(0)
  })
  it('tap on empty queue opens the empty Inbox list, no effects', () => {
    const r = run(initialState(), g('tap'))
    expect(r.s.screen).toBe('agent')
    expect(r.fx).toEqual([])
  })
  it('tap opens first pending card; non-pending are skipped', () => {
    const s0 = run(
      initialState(),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [card('1', { status: 'done' }), card('2')] },
      }),
    ).s
    expect(run(s0, g('tap')).s.cardId).toBe('2')
  })
  it('double tap on idle shuts down', () => {
    expect(run(initialState(), g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
  })
  it('skip then 2x at once on IDLE is not an exit; after the window it is', () => {
    const skipped = run(withQueue(1), g('tap'), ...LATER).s
    expect(skipped.screen).toBe('idle')
    expect(run(skipped, g('double_tap')).fx).toEqual([])
    expect(run(skipped, tick(EXIT_GUARD_MS - 1), g('double_tap')).fx).toEqual([])
    expect(run(skipped, tick(EXIT_GUARD_MS), g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
  })
  it('leaving DONE/FAILED for IDLE opens the same exit window', () => {
    for (const screen of ['done', 'failed'] as const) {
      const s = { ...open(1), screen }
      const idle = run(s, g('double_tap')).s
      expect(idle.screen).toBe('idle')
      expect(run(idle, g('double_tap')).fx).toEqual([])
    }
  })
  it('a fresh start (no work screen before) exits at once', () => {
    expect(run(initialState(), g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
  })
  it('double tap elsewhere never shuts down', () => {
    expect(run(open(2), g('double_tap')).fx.some((f) => f.kind === 'shutdown')).toBe(false)
  })
})

describe('card screen', () => {
  it('tap approves once and opens SENDING (optimistic approved)', () => {
    const a = run(open(2), g('tap'))
    expect(a.fx).toEqual([
      { kind: 'decide', cardId: '1', decision: 'approve', version: 1 },
      { kind: 'persist' },
    ])
    expect(currentCard(a.s)?.status).toBe('approved')
    expect(a.s.screen).toBe('sending')
  })
  it('tap on the catch-up card decides approve but never opens SENDING', () => {
    const base = run(
      initialState(),
      srv({
        type: 'hello',
        payload: {
          ...HELLO,
          status: status(),
          queue: [card('1', { source: 'catch_up' }), card('2')],
        },
      }),
      g('tap'),
    ).s
    const a = run(base, g('tap'))
    expect(a.fx[0]).toEqual({ kind: 'decide', cardId: '1', decision: 'approve', version: 1 })
    expect(a.s.screen).toBe('card')
    expect(a.s.cardId).toBe('2')
  })
  it('does not double decide on executing', () => {
    const s = run(
      open(1),
      srv({ type: 'card.update', payload: card('1', { status: 'executing' }) }),
    ).s
    expect(run(s, g('tap')).fx).toEqual([])
  })
  it('expired card cannot be approved or edited', () => {
    const s = run(
      open(2),
      srv({ type: 'card.update', payload: card('1', { status: 'expired' }) }),
    ).s
    expect(s.screen).toBe('card')
    expect(run(s, g('tap')).fx).toEqual([])
    expect(run(s, g('long_press')).s.screen).toBe('card')
  })
  it('menu «Later» skips: effect, next card, last one goes to idle', () => {
    const a = run(open(2), ...LATER)
    expect(a.fx[0]).toEqual({ kind: 'decide', cardId: '1', decision: 'skip', version: 1 })
    expect(a.s.cardId).toBe('2')
    const b = run(a.s, ...LATER)
    expect(b.s.screen).toBe('idle')
    expect(waitingCount(b.s)).toBe(0)
  })
  it('double tap on a card the server already holds goes on without a decision', () => {
    const r = run(
      open(2),
      srv({ type: 'card.update', payload: card('1', { status: 'executing' }) }),
      g('double_tap'),
    )
    expect(r.s.cardId).toBe('2')
    expect(r.fx.filter((f) => f.kind === 'decide')).toHaveLength(0)
  })
  it('swipe: up = prev, down = next, clamped at both ends', () => {
    const s = open(3)
    expect(run(s, g('swipe_up')).s.index).toBe(0)
    const d = run(s, ...NEXT, ...NEXT)
    expect(d.s.index).toBe(2)
    expect(run(d.s, g('swipe_up')).s.cardId).toBe('2')
  })
  it('long press starts voice edit for this card; release goes to thinking', () => {
    const a = run(open(2), g('long_press'))
    expect(a.s.screen).toBe('listening')
    expect(a.fx).toEqual([{ kind: 'mic', on: true, purpose: 'edit', cardId: '1' }])
    const b = run(a.s, g('long_release'))
    expect(b.s.screen).toBe('thinking')
    expect(b.s.thinkingFor).toBe('1')
    expect(b.fx).toEqual([{ kind: 'mic', on: false }])
  })
  it('edited card.update returns from thinking to the card', () => {
    const s = run(open(2), g('long_press'), g('long_release')).s
    const r = run(s, srv({ type: 'card.update', payload: card('1', { gist: 'new' }) })).s
    expect(r.screen).toBe('card')
    expect(currentCard(r)?.gist).toBe('new')
  })
})

describe('Show photo to AI', () => {
  const photo = (over: Partial<Card> = {}): Card => card('1', { has_photo: true, ...over })
  const onPhoto = (): AppState =>
    run(
      initialState(),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [photo({ version: 3 }), card('2')] },
      }),
      g('tap'),
    ).s
  it('menu on a card with a photo: card.look with its version, THINKING', () => {
    const r = run(onPhoto(), menu('look'))
    expect(r.fx).toEqual([{ kind: 'look', cardId: '1', version: 3 }])
    expect(r.s).toMatchObject({ screen: 'thinking', thinkingFor: '1', thinkingEdit: true })
  })
  it('CARD -> THINKING -> CARD: the server thinking update does not end the wait', () => {
    const s = run(onPhoto(), menu('look')).s
    const mid = run(
      s,
      srv({ type: 'card.update', payload: photo({ version: 4, status: 'thinking' }) }),
    )
    expect(mid.s.screen).toBe('thinking')
    const done = run(
      mid.s,
      srv({ type: 'card.update', payload: photo({ version: 5, preview: 'seen it' }) }),
    ).s
    expect(done.screen).toBe('card')
    expect(currentCard(done)).toMatchObject({ version: 5, preview: 'seen it' })
  })
  const multi = (over: Partial<Card> = {}): Card => card('1', { parts: 3, ...over })
  const onMulti = (): AppState =>
    run(
      initialState(),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [multi({ version: 3 }), card('2')] },
      }),
      g('tap'),
    ).s
  it('menu split on a card of 3 messages: card.decide split with its version, THINKING', () => {
    const r = run(onMulti(), menu('split'))
    expect(r.fx).toEqual([{ kind: 'split', cardId: '1', version: 3 }])
    expect(r.s).toMatchObject({ screen: 'thinking', thinkingFor: '1', thinkingEdit: true })
  })
  it('split: the skipped card update ends the wait on IDLE, new cards arrive as card.new', () => {
    const s = run(onMulti(), menu('split')).s
    const r = run(
      s,
      srv({ type: 'card.update', payload: multi({ version: 4, status: 'skipped' }) }),
    )
    expect(r.s).toMatchObject({ screen: 'idle', thinkingFor: null })
    expect(r.s.queue.find((c) => c.id === '1')?.status).toBe('skipped')
  })
  it('split errors while waiting: FAILED with a clear text, the card stays pending', () => {
    const s = run(onMulti(), menu('split')).s
    const fail = (code: 'bad_request' | 'stale_card', message: string) =>
      run(s, srv({ type: 'error', payload: { code, message } })).s
    expect(fail('bad_request', 'Split unavailable')).toMatchObject({
      screen: 'failed',
      failureText: copy.failed.splitUnavailable,
    })
    expect(fail('stale_card', 'stale card').failureText).toBe(copy.failed.stale)
    expect(fail('bad_request', 'Split unavailable').queue.find((c) => c.id === '1')?.status).toBe(
      'pending',
    )
  })
  it('split: one message, wrong screen or unsynced card: nothing happens', () => {
    expect(run(open(2), menu('split'))).toMatchObject({ fx: [], s: { screen: 'card' } })
    const one = run(onMulti(), { kind: 'queue', queue: [multi({ parts: 1 })] }, menu('split'))
    expect(one.fx.some((f) => f.kind === 'split')).toBe(false)
    const idle = run(
      initialState(),
      srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: [multi()] } }),
      menu('split'),
    )
    expect(idle.fx.some((f) => f.kind === 'split')).toBe(false)
    const snap = run(
      initialState(),
      { kind: 'restored', snapshot: { queue: [multi()] } },
      g('tap'),
      menu('split'),
    )
    expect(snap.fx.some((f) => f.kind === 'split')).toBe(false)
  })
  it('no photo, wrong screen or unsynced card: nothing happens', () => {
    expect(run(open(2), menu('look'))).toMatchObject({ fx: [], s: { screen: 'card' } })
    const idleWith = run(
      initialState(),
      srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: [photo()] } }),
      menu('look'),
    )
    expect(idleWith.fx.some((f) => f.kind === 'look')).toBe(false)
    expect(idleWith.s.screen).toBe('idle')
    const fromSnapshot = run(
      initialState(),
      { kind: 'restored', snapshot: { queue: [photo()] } },
      g('tap'),
      menu('look'),
    )
    expect(fromSnapshot.s.screen).toBe('card')
    expect(fromSnapshot.fx.some((f) => f.kind === 'look')).toBe(false)
  })
  it('the server error while waiting shows FAILED, the card stays pending', () => {
    const s = run(onPhoto(), menu('look')).s
    const r = run(
      s,
      srv({ type: 'error', payload: { code: 'bad_request', message: 'Photo unavailable' } }),
    )
    expect(r.s.screen).toBe('failed')
    expect(r.s.failureText).toBe(copy.failed.photoUnavailable)
    expect(copy.failed.photoUnavailable).toBe('Photo unavailable')
    expect(r.s.queue.find((c) => c.id === '1')?.status).toBe('pending')
  })
  it('any other server error while waiting: generic text', () => {
    const r = run(
      run(onPhoto(), menu('look')).s,
      srv({ type: 'error', payload: { code: 'internal', message: 'boom' } }),
    )
    expect(r.s.failureText).toBe(copy.failed.unknown)
  })
})

describe('voice edit never reveals a stale card', () => {
  const editing = (): AppState => run(open(2), g('long_press'), g('long_release')).s
  it('card.new from another chat keeps THINKING; tap cannot approve stale card', () => {
    const r = run(editing(), srv({ type: 'card.new', payload: card('7') }), g('tap'))
    expect(r.s.screen).toBe('thinking')
    expect(r.fx.some((f) => f.kind === 'decide')).toBe(false)
  })
  it('hello and queue with the stale card keep THINKING', () => {
    const q = [card('1'), card('2')]
    expect(
      run(editing(), srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: q } })).s
        .screen,
    ).toBe('thinking')
    expect(run(editing(), { kind: 'queue', queue: q }).s.screen).toBe('thinking')
  })
  it('only card.update for the edited card leaves THINKING', () => {
    const r = run(editing(), srv({ type: 'card.update', payload: card('1', { gist: 'v2' }) })).s
    expect(r.screen).toBe('card')
    expect(r.cardId).toBe('1')
  })
})

describe('thinking always ends', () => {
  const waiting = (): AppState =>
    run(initialState(), srv({ type: 'card.thinking', payload: { card_id: '9', from: 'X' } })).s
  const command = (): AppState => run(initialState(), g('long_press'), g('long_release')).s
  it('card.failed for the awaited id (not in queue) shows FAILED and clears the wait', () => {
    const r = run(
      waiting(),
      srv({ type: 'card.failed', payload: { card_id: '9', error: 'boom' } }),
    ).s
    expect(r.screen).toBe('failed')
    expect(r.thinkingFor).toBeNull()
    expect(run(r, tick(TIMERS.failedMs)).s.screen).toBe('idle')
  })
  it('server error during THINKING shows FAILED with the copy reason', () => {
    const r = run(
      waiting(),
      srv({ type: 'error', payload: { code: 'internal', message: 'secret text' } }),
    ).s
    expect(r.screen).toBe('failed')
    expect(r.failureText).toBe(copy.failed.unknown)
    expect(run(r, tick(TIMERS.failedMs)).s.screen).toBe('idle')
  })
  it('timeout: THINKING longer than thinkingTimeoutMs becomes FAILED', () => {
    expect(run(waiting(), tick(TIMERS.thinkingTimeoutMs - 1)).s.screen).toBe('thinking')
    const r = run(waiting(), tick(TIMERS.thinkingTimeoutMs)).s
    expect(r.screen).toBe('failed')
    expect(r.failureText).toBe(copy.failed.timeout)
    expect(r.thinkingFor).toBeNull()
  })
  it('awaited card arrives with a final status: wait is dropped, THINKING ends', () => {
    const r = run(waiting(), srv({ type: 'card.new', payload: card('9', { status: 'skipped' }) })).s
    expect(r.thinkingFor).toBeNull()
    expect(r.screen).toBe('idle')
  })
  it('awaited card arrives while the user reads another card: wait is dropped', () => {
    const s = run(open(1), srv({ type: 'card.thinking', payload: { card_id: '9', from: 'X' } })).s
    const r = run(s, srv({ type: 'card.new', payload: card('9') })).s
    expect(r.screen).toBe('card')
    expect(r.thinkingFor).toBeNull()
  })
  it('edited card removed from the queue ends THINKING', () => {
    const s = run(open(2), g('long_press'), g('long_release')).s
    expect(run(s, { kind: 'queue', queue: [card('2')] }).s.screen).toBe('idle')
  })
  it('DONE that interrupted THINKING of a command resumes THINKING, not IDLE', () => {
    const d = run(
      command(),
      { kind: 'queue', queue: [card('5', { status: 'executing' })] },
      srv({ type: 'card.done', payload: { card_id: '5', summary: ['ok'] } }),
    ).s
    expect(d.screen).toBe('done')
    expect(run(d, tick(TIMERS.doneMs)).s.screen).toBe('thinking')
    expect(run(d, g('double_tap')).s.screen).toBe('thinking')
  })
  it('the awaited card arriving during DONE shows that card afterwards', () => {
    const d = run(
      command(),
      srv({ type: 'card.done', payload: { card_id: '5', summary: ['ok'] } }),
      srv({ type: 'card.new', payload: card('6') }),
    ).s
    const r = run(d, tick(TIMERS.doneMs)).s
    expect(r.screen).toBe('card')
    expect(r.cardId).toBe('6')
  })
  it('DONE of the awaited card itself does not resume THINKING', () => {
    const d = run(
      waiting(),
      srv({ type: 'card.done', payload: { card_id: '9', summary: ['ok'] } }),
    ).s
    expect(run(d, tick(TIMERS.doneMs)).s.screen).toBe('idle')
  })
})

describe('undo window (SENDING)', () => {
  const approved = (undo_ms = 5000): AppEvent =>
    srv({ type: 'card.update', payload: card('1', { status: 'approved', undo_ms }) })
  /** Тап на карточке 1 из двух, сервер подтвердил окно. */
  const sending = (): AppState => run(open(2), g('tap'), approved()).s
  const decides = (fx: Effect[]) => fx.filter((f) => f.kind === 'decide')

  it('countdown starts from the server value and runs on ticks', () => {
    const s = sending()
    expect([s.screen, s.undoLeftMs]).toEqual(['sending', 5000])
    expect(run(s, tick(2000)).s.undoLeftMs).toBe(3000)
    expect(run(s, tick(9000)).s.undoLeftMs).toBe(0)
  })

  it('swipe pages a long reply on SENDING, tap still undoes', () => {
    const preview = Array.from({ length: 100 }, (_, i) => `word${i}`)
      .join(' ')
      .slice(0, 600)
    const upd = (over: Partial<Card>): AppEvent =>
      srv({ type: 'card.update', payload: card('1', { preview, ...over }) })
    const reads = Array.from({ length: readPages(card('1', { preview })) - 1 }, () =>
      g('swipe_down'),
    )
    const s = run(
      open(1),
      upd({}),
      tick(APPROVE_GUARD_MS),
      g('tap'), // длинный черновик: тап открывает «Показать целиком»
      ...reads,
      g('tap'),
      upd({ status: 'approved', undo_ms: 5000 }),
    ).s
    expect(s.screen).toBe('sending')
    expect(replyPageOf(s)).toBe(0)
    const last = replyPages(card('1', { preview }), SEND_LINES).length - 1
    expect(last).toBeGreaterThan(0)
    const p1 = run(s, g('swipe_down'))
    expect([p1.s.screen, replyPageOf(p1.s), p1.s.undoing, p1.fx]).toEqual(['sending', 1, false, []])
    expect(replyPageOf(run(p1.s, g('swipe_up')).s)).toBe(0)
    expect(replyPageOf(run(s, g('swipe_up')).s)).toBe(0)
    expect(replyPageOf(run(s, ...reads).s)).toBe(last)
    expect(decides(run(p1.s, g('tap')).fx)).toEqual([
      { kind: 'decide', cardId: '1', decision: 'undo', version: 1 },
    ])
  })

  for (const gesture of ['tap', 'double_tap'] as const)
    it(`${gesture} in the window = undo: SENDING Undoing…, no optimistic return`, () => {
      const r = run(sending(), tick(2000), g(gesture))
      expect(decides(r.fx)).toEqual([{ kind: 'decide', cardId: '1', decision: 'undo', version: 1 }])
      expect([r.s.screen, r.s.undoing]).toEqual(['sending', true])
      expect(currentCard(r.s)).toMatchObject({ status: 'approved', version: 1 })
      expect(decides(run(r.s, g('tap')).fx)).toEqual([]) // second undo is not sent
    })

  it('undo inside the reserve is not sent; the screen already says Sending…', () => {
    const s = run(sending(), tick(5000 - UNDO_RESERVE_MS)).s
    expect(s.undoLeftMs).toBe(UNDO_RESERVE_MS)
    expect(decides(run(s, g('tap')).fx)).toEqual([])
    // F4-1: счёт доходит до 1, но без «Тап — отменить» (запас на сеть)
    expect(pageFor(s).containers.find((c) => c.name === 'hint')?.content).toBe(copy.sending.late(1))
    const before = run(sending(), tick(5000 - UNDO_RESERVE_MS - 1)).s
    expect(decides(run(before, g('tap')).fx)).toHaveLength(1)
  })

  it('undo -> Undoing… -> pending v+1 -> CARD, tap guarded then approves v2', () => {
    const u = run(sending(), g('tap')).s
    expect(pageFor(u).containers.find((c) => c.name === 'hint')?.content).toBe('Undoing…')
    const toast = run(u, srv({ type: 'card.update', payload: card('1', { version: 2 }) })).s
    expect(toast.screen).toBe('undone') // F4-2: тост, потом карточка
    const back = run(toast, tick(TIMERS.toastMs)).s
    expect([back.screen, back.undoing, back.cardId]).toEqual(['card', false, '1'])
    expect(decides(run(back, g('tap')).fx)).toEqual([])
    expect(decides(run(back, tick(APPROVE_GUARD_MS), g('tap')).fx)).toEqual([
      { kind: 'decide', cardId: '1', decision: 'approve', version: 2 },
    ])
  })

  it('undo -> executing: FAILED undoFailed (the message is going out)', () => {
    const u = run(sending(), g('tap')).s
    const s = run(u, srv({ type: 'card.update', payload: card('1', { status: 'executing' }) })).s
    expect([s.screen, s.failureText, s.undoing]).toEqual(['failed', copy.failed.undoFailed, false])
  })

  it('undo -> done: FAILED undoFailed too', () => {
    const u = run(sending(), g('tap')).s
    const s = run(u, srv({ type: 'card.done', payload: { card_id: '1', summary: ['ok'] } })).s
    expect([s.screen, s.failureText]).toEqual(['failed', copy.failed.undoFailed])
  })

  it('after the window gestures do nothing; the result takes the screen', () => {
    const late = run(sending(), tick(5000)).s
    expect(decides(run(late, g('tap')).fx)).toEqual([])
    expect(decides(run(late, g('double_tap')).fx)).toEqual([])
    const ex = run(
      late,
      srv({ type: 'card.update', payload: card('1', { status: 'executing' }) }),
    ).s
    expect([ex.screen, ex.undoLeftMs]).toEqual(['sending', 0])
    expect(decides(run(ex, g('tap')).fx)).toEqual([])
    const done = run(ex, srv({ type: 'card.done', payload: { card_id: '1', summary: ['ok'] } })).s
    expect(done.screen).toBe('done')
    expect(run(done, tick(TIMERS.doneMs)).s.screen).toBe('card')
  })

  it('without the server value the gesture still undoes (the window may be open)', () => {
    const r = run(open(2), g('tap'), g('tap'))
    expect(decides(r.fx).map((f) => f.kind === 'decide' && f.decision)).toEqual(['approve', 'undo'])
  })

  it('server returns the card to pending (restart in the window): leave SENDING', () => {
    const r = run(sending(), srv({ type: 'card.update', payload: card('1', { version: 2 }) }))
    expect(r.s.screen).toBe('undone')
    expect(run(r.s, tick(TIMERS.toastMs)).s.screen).toBe('card')
    expect(decides(r.fx)).toEqual([])
  })

  it('failed undo: the card stays approved and FAILED says it is still sending', () => {
    const s = run(sending(), g('tap'), { kind: 'decide_failed', cardId: '1', decision: 'undo' }).s
    expect(s.screen).toBe('failed')
    expect(s.failureText).toBe(copy.failed.undoFailed)
    expect(s.queue.find((c) => c.id === '1')).toMatchObject({ status: 'approved', version: 1 })
  })

  it('failed approve from SENDING: pending again, FAILED, then back to the card', () => {
    const s = run(open(2), g('tap'), { kind: 'decide_failed', cardId: '1', decision: 'approve' }).s
    expect([s.screen, s.failureText]).toEqual(['failed', copy.failed.notSent])
    expect(run(s, tick(TIMERS.failedMs)).s.screen).toBe('card')
  })
})

describe('decide and mic failures', () => {
  it('decide_failed: approved card is pending again and FAILED shows, then back to the card', () => {
    const s = run(open(2), g('tap')).s
    expect(currentCard(s)?.status).toBe('approved')
    const r = run(s, { kind: 'decide_failed', cardId: '1', decision: 'approve' }).s
    expect(r.screen).toBe('failed')
    expect(r.failureText).toBe(copy.failed.notSent)
    expect(r.queue.find((c) => c.id === '1')?.status).toBe('pending')
    const back = run(r, tick(TIMERS.failedMs)).s
    expect(back.screen).toBe('card')
    expect(back.cardId).toBe('1')
  })
  it('decide_failed after skip restores the skipped card', () => {
    const s = run(open(2), ...LATER).s
    const r = run(s, { kind: 'decide_failed', cardId: '1', decision: 'skip' }).s
    expect(r.queue.find((c) => c.id === '1')?.status).toBe('pending')
  })
  it('mic_failed on LISTENING shows FAILED and returns to the origin', () => {
    const l = run(open(1), g('long_press')).s
    const r = run(l, { kind: 'mic_failed' }).s
    expect(r.screen).toBe('failed')
    expect(r.failureText).toBe(copy.failed.micUnavailable)
    expect(run(r, tick(TIMERS.failedMs)).s.screen).toBe('card')
    expect(
      run(run(initialState(), g('long_press'), { kind: 'mic_failed' }).s, tick(TIMERS.failedMs)).s
        .screen,
    ).toBe('idle')
  })
  it('mic_failed outside LISTENING is ignored', () => {
    const s = open(1)
    expect(run(s, { kind: 'mic_failed' }).s).toEqual(s)
  })
})

describe('approve guard', () => {
  const approves = (r: { fx: Effect[] }): boolean =>
    r.fx.some((f) => f.kind === 'decide' && f.decision === 'approve')
  const auto = (): AppState =>
    run(
      initialState(),
      g('long_press'),
      g('long_release'),
      srv({ type: 'card.new', payload: card('5') }),
    ).s
  it('card auto-opened from THINKING ignores taps until the guard elapses', () => {
    expect(approves(run(auto(), g('tap')))).toBe(false)
    expect(approves(run(auto(), tick(APPROVE_GUARD_MS - 1), g('tap')))).toBe(false)
    expect(approves(run(auto(), tick(APPROVE_GUARD_MS - 1), tick(1), g('tap')))).toBe(true)
  })
  it('a tap inside the guard has no effect at all (card stays pending)', () => {
    expect(currentCard(run(auto(), g('tap')).s)?.status).toBe('pending')
  })
  it('queue replacing the current card restarts the guard', () => {
    const s = run(
      open(2),
      srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: [card('2')] } }),
    ).s
    expect(s.cardId).toBe('2')
    expect(approves(run(s, g('tap')))).toBe(false)
    expect(approves(run(s, tick(APPROVE_GUARD_MS), g('tap')))).toBe(true)
  })
  it('card.update changing preview or actions restarts the guard; same content does not', () => {
    const s = open(1)
    const upd = (over: Partial<Card>): AppEvent =>
      srv({ type: 'card.update', payload: card('1', over) })
    expect(approves(run(s, upd({ preview: 'other' }), g('tap')))).toBe(false)
    expect(
      approves(run(s, upd({ actions: [{ kind: 'reminder.create' } as never] }), g('tap'))),
    ).toBe(false)
    expect(approves(run(s, upd({}), g('tap')))).toBe(true)
  })
  it('card.update changing only the incoming text restarts the guard', () => {
    const s = open(1)
    const upd = srv({ type: 'card.update', payload: card('1', { incoming: 'new text' }) })
    expect(approves(run(s, upd, g('tap')))).toBe(false)
    expect(approves(run(s, upd, tick(APPROVE_GUARD_MS), g('tap')))).toBe(true)
  })
  it('swipe and open-by-tap are user actions: approve is immediate', () => {
    expect(approves(run(open(2), ...NEXT, g('tap')))).toBe(true)
  })
  it('after skip (2×) the next card is guarded', () => {
    expect(approves(run(open(2), ...LATER, g('tap')))).toBe(false)
  })
})

describe('background and closing', () => {
  it('background during LISTENING cancels the mic and returns to the origin', () => {
    const a = run(initialState(), g('long_press'), { kind: 'background' })
    expect(a.fx).toContainEqual({ kind: 'mic_cancel' })
    expect(a.s.screen).toBe('idle')
    const b = run(open(1), g('long_press'), { kind: 'background' })
    expect(b.s.screen).toBe('card')
    expect(b.fx).toContainEqual({ kind: 'mic_cancel' })
  })
  it('menu click then FOREGROUND_EXIT (4, click, 5) keeps LISTENING alive; later exit cancels', () => {
    const a = run(initialState(), menu('command'), { kind: 'background' })
    expect(a.s.screen).toBe('listening')
    expect(a.fx.some((f) => f.kind === 'mic_cancel')).toBe(false)
    const b = run(a.s, tick(MENU_BACKGROUND_GRACE_MS), { kind: 'background' })
    expect(b.s.screen).toBe('idle')
    expect(b.fx).toContainEqual({ kind: 'mic_cancel' })
  })
  it('background elsewhere changes nothing', () => {
    const s = open(1)
    const r = run(s, { kind: 'background' })
    expect(r.s).toEqual(s)
    expect(r.fx).toEqual([])
  })
  it('double tap on PAIRING and on OFFLINE shuts down', () => {
    expect(run(initialState('pairing'), g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
    const off = run(open(1), { kind: 'connection', up: false }).s
    expect(run(off, g('double_tap')).fx).toEqual([{ kind: 'shutdown' }])
    expect(run(off, g('tap')).fx).toEqual([])
  })
})

describe('snapshot', () => {
  it('snapshotOf keeps pending and in-flight (approved/executing) cards, not finished ones', () => {
    const s = run(withQueue(3), g('tap'), g('tap')).s // card 1 approved
    expect(s.queue.find((c) => c.id === '1')?.status).toBe('approved')
    expect(snapshotOf(s).queue.map((c) => c.id)).toEqual(['1', '2', '3'])
    const done = {
      ...s,
      queue: s.queue.map((c) => (c.id === '1' ? { ...c, status: 'done' as const } : c)),
    }
    expect(snapshotOf(done).queue.map((c) => c.id)).toEqual(['2', '3'])
  })
  it('snapshotOf never persists raw incoming text (INV-5)', () => {
    const s = run(
      initialState(),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [card('1', { incoming: 'secret text' })] },
      }),
    ).s
    expect(JSON.stringify(snapshotOf(s))).not.toContain('secret text')
  })
  const restored = (): AppState =>
    run(initialState(), { kind: 'restored', snapshot: snapshotOf(withQueue(2)) }).s
  it('restored cards are display-only: no decide on tap or double tap, no voice edit', () => {
    const o = run(restored(), g('tap')) // opens
    expect(o.s.screen).toBe('card')
    const t = run(o.s, g('tap'), g('long_press'))
    expect(t.fx).toEqual([])
    expect(t.s.screen).toBe('card')
    expect(currentCard(t.s)?.status).toBe('pending')
    const d = run(o.s, g('double_tap'))
    expect(d.fx.some((f) => f.kind === 'decide')).toBe(false)
  })
  it('hello or queue from the server makes restored cards decidable', () => {
    for (const ev of [
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [card('1'), card('2')] },
      }),
      { kind: 'queue', queue: [card('1'), card('2')] } as AppEvent,
    ]) {
      const s = run(restored(), g('tap'), ev, tick(APPROVE_GUARD_MS)).s
      expect(run(s, g('tap')).fx).toContainEqual({
        kind: 'decide',
        cardId: '1',
        decision: 'approve',
        version: 1,
      })
    }
  })
})

describe('listening', () => {
  it('long press on idle starts command, release goes to thinking', () => {
    const a = run(initialState(), g('long_press'))
    expect(a.fx).toEqual([{ kind: 'mic', on: true, purpose: 'command', context: 'home' }])
    expect(run(a.s, g('long_release')).s.screen).toBe('thinking')
  })
  it('menu command: tap ends it, release does not; hold: tap does nothing', () => {
    const m = run(initialState(), menu('command')).s
    expect(m.screen).toBe('listening')
    expect(run(m, g('long_release')).s.screen).toBe('listening')
    expect(run(m, g('tap')).s.screen).toBe('thinking')
    const h = run(initialState(), g('long_press')).s
    expect(run(h, g('tap')).s.screen).toBe('listening')
  })
  it('double tap cancels and returns where it came from', () => {
    const a = run(open(2), menu('command'), g('double_tap'))
    expect(a.fx).toContainEqual({ kind: 'mic_cancel' })
    expect(a.s.screen).toBe('card')
    expect(run(initialState(), g('long_press'), g('double_tap')).s.screen).toBe('idle')
  })
  it('20 s timeout sends the recording', () => {
    const a = run(initialState(), g('long_press'), tick(TIMERS.recordMs - 1))
    expect(a.s.screen).toBe('listening')
    const b = run(a.s, tick(1))
    expect(b.s.screen).toBe('thinking')
    expect(b.fx).toContainEqual({ kind: 'mic', on: false })
  })
  it('audio level is clamped and only kept while listening', () => {
    const l = run(initialState(), g('long_press'), { kind: 'audio_level', level: 7 }).s
    expect(l.level).toBe(1)
    expect(run(initialState(), { kind: 'audio_level', level: 0.5 }).s.level).toBe(0)
  })
  it('card.new while listening does not interrupt', () => {
    const r = run(initialState(), g('long_press'), srv({ type: 'card.new', payload: card('1') }))
    expect(r.s.screen).toBe('listening')
    expect(waitingCount(r.s)).toBe(1)
  })
  it('card.done while listening does not interrupt either', () => {
    const s = run(
      open(2),
      menu('command'),
      srv({ type: 'card.done', payload: { card_id: '2', summary: ['x'] } }),
    ).s
    expect(s.screen).toBe('listening')
  })
})

describe('thinking', () => {
  it('card.thinking from idle shows thinking, steps keep last 3', () => {
    const r = run(
      initialState(),
      srv({ type: 'card.thinking', payload: { card_id: '9', from: 'X' } }),
      ...['a', 'b', 'c', 'd'].map((text) =>
        srv({ type: 'agent.step', payload: { card_id: '9', text } }),
      ),
    ).s
    expect(r.screen).toBe('thinking')
    expect(r.steps).toEqual(['b', 'c', 'd'])
  })
  it('card.thinking while reading a card does not yank the screen', () => {
    const s = run(open(1), srv({ type: 'card.thinking', payload: { card_id: '9', from: 'X' } })).s
    expect(s.screen).toBe('card')
  })
  it('Still working after 15 s', () => {
    const s = run(
      initialState(),
      srv({ type: 'card.thinking', payload: { card_id: '9', from: 'X' } }),
    ).s
    expect(run(s, tick(TIMERS.thinkingSlowMs - 1)).s.slow).toBe(false)
    expect(run(s, tick(TIMERS.thinkingSlowMs)).s.slow).toBe(true)
  })
  it('first ready card leaves thinking', () => {
    const s = run(initialState(), g('long_press'), g('long_release')).s
    const r = run(s, srv({ type: 'card.new', payload: card('5') })).s
    expect(r.screen).toBe('card')
    expect(r.cardId).toBe('5')
  })
  it('double tap leaves thinking for idle', () => {
    const s = run(initialState(), g('long_press'), g('long_release'), g('double_tap')).s
    expect(s.screen).toBe('idle')
  })
})

describe('done and failed', () => {
  it('card.done shows summary ~1 s, then next card', () => {
    const s = run(
      open(2),
      g('tap'),
      srv({ type: 'card.done', payload: { card_id: '1', summary: ['Sent'] } }),
    ).s
    expect(s.screen).toBe('done')
    expect(s.doneSummary).toEqual(['Sent'])
    expect(run(s, tick(TIMERS.doneMs - 1)).s.screen).toBe('done')
    const n = run(s, tick(TIMERS.doneMs)).s
    expect(n.screen).toBe('card')
    expect(n.cardId).toBe('2')
  })
  it('last card done goes to idle with count 0', () => {
    const s = run(
      open(1),
      g('tap'),
      srv({ type: 'card.done', payload: { card_id: '1', summary: [] } }),
      tick(TIMERS.doneMs),
    ).s
    expect(s.screen).toBe('idle')
    expect(waitingCount(s)).toBe(0)
  })
  it('done seen from idle returns to idle, not to a card', () => {
    const s = run(
      withQueue(2),
      srv({ type: 'card.done', payload: { card_id: '1', summary: [] } }),
      tick(TIMERS.doneMs),
    ).s
    expect(s.screen).toBe('idle')
  })
  it('double tap skips the done screen', () => {
    expect(
      run(
        open(2),
        g('tap'),
        srv({ type: 'card.done', payload: { card_id: '1', summary: [] } }),
        g('double_tap'),
      ).s.screen,
    ).toBe('card')
  })
  it('card.failed shows reason then continues', () => {
    const s = run(
      open(2),
      g('tap'),
      srv({ type: 'card.failed', payload: { card_id: '1', error: 'boom' } }),
    ).s
    expect(s.screen).toBe('failed')
    expect(s.failureText).toBe(copy.failed.unknown)
    const n = run(s, tick(TIMERS.failedMs)).s
    expect(n.screen).toBe('card')
    expect(n.cardId).toBe('2')
  })
  it('done/failed for an id not in the queue still show the result', () => {
    const s = open(1)
    const d = run(s, srv({ type: 'card.done', payload: { card_id: 'zz', summary: ['ok'] } })).s
    expect(d.screen).toBe('done')
    expect(d.queue).toEqual(s.queue)
    const f = run(s, srv({ type: 'card.failed', payload: { card_id: 'zz', error: 'x' } })).s
    expect(f.screen).toBe('failed')
    expect(f.failureText).toBe(copy.failed.unknown)
  })
})

describe('offline and pairing', () => {
  it('any screen goes offline and back to the previous one', () => {
    for (const s of [
      initialState(),
      open(2),
      run(initialState(), srv({ type: 'card.thinking', payload: { card_id: '9', from: 'X' } })).s,
    ]) {
      const off = run(s, { kind: 'connection', up: false }).s
      expect(off.screen).toBe('offline')
      expect(run(off, { kind: 'connection', up: true }).s.screen).toBe(s.screen)
    }
  })
  it('offline during recording cancels the mic and returns to the origin', () => {
    const a = run(initialState(), g('long_press'), { kind: 'connection', up: false })
    expect(a.fx).toContainEqual({ kind: 'mic_cancel' })
    expect(run(a.s, { kind: 'connection', up: true }).s.screen).toBe('idle')
  })
  it('gestures are ignored while offline; repeated down/up are harmless', () => {
    const off = run(initialState(), { kind: 'connection', up: false }).s
    expect(run(off, g('tap')).fx).toEqual([])
    expect(run(off, { kind: 'connection', up: false }).s).toEqual(off)
    expect(run(initialState(), { kind: 'connection', up: true }).s).toEqual(initialState())
  })
  it('pairing ignores gestures and connection; hello finishes pairing', () => {
    const p = initialState('pairing')
    expect(run(p, g('tap'), g('long_press'), { kind: 'connection', up: false }).s.screen).toBe(
      'pairing',
    )
    expect(
      run(p, srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: [] } })).s.screen,
    ).toBe('idle')
  })
  it('pairing event shows code and url, drops the token, leaves any screen', () => {
    const s = run(open(2), { kind: 'pairing', code: null, url: 'http://x/pair' }).s
    expect(s.screen).toBe('pairing')
    expect(s.pairing).toEqual({ code: null, url: 'http://x/pair' })
    const t = run(s, { kind: 'pairing', code: '123456', url: 'http://x/pair' }).s
    expect(t.pairing.code).toBe('123456')
    expect(t.screenMs).toBe(s.screenMs)
  })
  it('pairing event during LISTENING cancels the mic', () => {
    const l = run(withQueue(1), g('long_press')).s
    expect(l.screen).toBe('listening')
    expect(run(l, { kind: 'pairing', code: null, url: 'u' }).fx).toContainEqual({
      kind: 'mic_cancel',
    })
  })
  it('stale_card: card.update rolls the optimistic approve back to the current card', () => {
    const a = run(open(2), g('tap')).s
    expect(currentCard(a)?.status).toBe('approved')
    const s = run(
      a,
      srv({ type: 'error', payload: { code: 'stale_card', message: 'stale' } }),
      srv({ type: 'card.update', payload: card('1', { version: 2, preview: 'newer' }) }),
    ).s
    expect(currentCard(s)).toMatchObject({ status: 'pending', version: 2, preview: 'newer' })
  })
  it('hello after reconnect keeps the current card if it still exists', () => {
    const s = run(open(3), ...NEXT, { kind: 'connection', up: false }).s
    const r = run(
      s,
      { kind: 'connection', up: true },
      srv({
        type: 'hello',
        payload: {
          ...HELLO,
          status: status(),
          queue: [card('1'), card('2'), card('3'), card('4')],
        },
      }),
    ).s
    expect(r.screen).toBe('card')
    expect(r.cardId).toBe('2')
  })
})

describe('menu', () => {
  it('pause/resume: effect and optimistic status', () => {
    const a = run(initialState(), menu('pause'))
    expect(a.fx).toEqual([{ kind: 'agent', state: 'paused' }])
    expect(a.s.status.agent).toBe('paused')
    expect(run(a.s, menu('resume')).fx).toEqual([{ kind: 'agent', state: 'live' }])
  })
  it('clear queue: effect, pending removed, card screen falls to idle', () => {
    const a = run(open(3), menu('clear'))
    expect(a.fx).toEqual([{ kind: 'clear_queue' }, { kind: 'persist' }])
    expect(a.s.screen).toBe('idle')
    expect(a.s.queue).toEqual([])
  })
  it('refresh = fetch_queue only', () => {
    expect(run(initialState(), menu('refresh')).fx).toEqual([{ kind: 'fetch_queue' }])
  })
  it('command from non-root screens is ignored', () => {
    const s = run(initialState(), g('long_press'), g('long_release')).s
    expect(run(s, menu('command')).s.screen).toBe('thinking')
  })
})

describe('server events and queue', () => {
  it('hello replaces queue and status', () => {
    const s = run(
      withQueue(3),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status({ done_today: 4 }), queue: [card('7')] },
      }),
    ).s
    expect(ids(s)).toEqual(['7'])
    expect(s.status.done_today).toBe(4)
  })
  it('status event replaces status, no persist', () => {
    const r = run(initialState(), srv({ type: 'status', payload: status({ waiting: 5 }) }))
    expect(r.s.status.waiting).toBe(5)
    expect(r.fx).toEqual([])
  })
  it('card.new appends sorted by created_at and persists', () => {
    const r = run(
      withQueue(2),
      srv({
        type: 'card.new',
        payload: card('1', { id: 'early', created_at: '2026-11-26T09:00:00Z' }),
      }),
    )
    expect(r.s.queue.map((c) => c.id)).toEqual(['early', '1', '2'])
    expect(r.fx).toEqual([{ kind: 'persist' }])
  })
  it('duplicate ids never duplicate cards', () => {
    const s = run(
      withQueue(1),
      srv({ type: 'card.new', payload: card('1', { gist: 'v2' }) }),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [card('2'), card('2')] },
      }),
    ).s
    expect(s.queue).toHaveLength(1)
    expect(
      run(withQueue(1), srv({ type: 'card.new', payload: card('1', { gist: 'v2' }) })).s.queue[0]
        ?.gist,
    ).toBe('v2')
  })
  it('card.update replaces by id; unknown id is ignored without persist', () => {
    const s = withQueue(2)
    const a = run(s, srv({ type: 'card.update', payload: card('2', { gist: 'upd' }) }))
    expect(a.s.queue[1]?.gist).toBe('upd')
    const b = run(s, srv({ type: 'card.update', payload: card('zz') }))
    expect(b.s).toEqual(s)
    expect(b.fx).toEqual([])
  })
  it('agent.step and pong never break state; error outside THINKING is ignored', () => {
    const s = open(1)
    expect(
      run(
        s,
        srv({ type: 'error', payload: { code: 'internal', message: 'y' } }),
        srv({ type: 'pong', payload: {} }),
      ).s,
    ).toEqual(s)
  })
  it('current card removed by server: moves to the next, then to idle', () => {
    const s = run(open(3), ...NEXT).s
    const a = run(s, { kind: 'queue', queue: [card('1'), card('3')] }).s
    expect(a.cardId).toBe('3')
    expect(a.index).toBe(1)
    const b = run(a, { kind: 'queue', queue: [card('1')] }).s
    expect(b.cardId).toBe('1')
    const c = run(b, { kind: 'queue', queue: [] }).s
    expect(c.screen).toBe('idle')
  })
  it('current card done via card.update (no event): moves on', () => {
    const s = run(
      open(2),
      srv({ type: 'card.update', payload: card('1', { status: 'skipped' }) }),
    ).s
    expect(s.cardId).toBe('2')
  })
  it('50 cards: navigation is clamped and stable', () => {
    const s = open(50)
    expect(s.queue).toHaveLength(50)
    const last = run(s, ...Array.from({ length: 200 }, () => g('swipe_down'))).s
    expect(last.index).toBe(49)
    expect(waitingCount(last)).toBe(50)
  })
  it('queue persists and token changes persist; restored does not echo', () => {
    const snap = snapshotOf(withQueue(2))
    const r = run(initialState(), { kind: 'restored', snapshot: { ...snap, token: 't' } })
    expect(r.s.token).toBe('t')
    expect(r.s.queue).toHaveLength(2)
    expect(r.fx).toEqual([])
  })
  it('restored ignores garbage and does not override a live queue', () => {
    expect(run(initialState(), { kind: 'restored', snapshot: { queue: 5 } }).s).toEqual(
      initialState(),
    )
    expect(run(initialState(), { kind: 'restored', snapshot: null }).s).toEqual(initialState())
  })
  it('restored token leaves pairing', () => {
    const r = run(initialState('pairing'), {
      kind: 'restored',
      snapshot: { queue: [], token: 't' },
    })
    expect(r.s.screen).toBe('idle')
  })
  it('card.new with a non-pending status is stored but not counted', () => {
    const s = run(
      initialState(),
      srv({ type: 'card.new', payload: card('1', { status: 'thinking' }) }),
    ).s
    expect(waitingCount(s)).toBe(0)
    expect(run(s, g('tap')).s.screen).not.toBe('card')
  })
})

describe('hello.recent', () => {
  const sent = (st: Card['status']): AppState => {
    const s = withQueue(2)
    return { ...s, queue: s.queue.map((c) => (c.id === '1' ? { ...c, status: st } : c)) }
  }
  const hello = (
    s: AppState,
    recent: { card_id: string; ok: boolean; summary: string[]; error: string }[],
  ): AppState =>
    run(
      s,
      srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: [card('2')], recent } }),
    ).s

  it('shows DONE for a card the client had approved', () => {
    const s = hello(sent('approved'), [{ card_id: '1', ok: true, summary: ['Sent'], error: '' }])
    expect(s.screen).toBe('done')
    expect(s.doneSummary).toEqual(['Sent'])
  })
  it('shows FAILED for an executing card', () => {
    const s = hello(sent('executing'), [{ card_id: '1', ok: false, summary: [], error: 'boom' }])
    expect(s.screen).toBe('failed')
    expect(s.failureText).toBe(copy.failed.unknown)
  })
  it('ignores results for cards the client did not send', () => {
    const r = [{ card_id: '1', ok: true, summary: ['Sent'], error: '' }]
    expect(hello(sent('pending'), r).screen).not.toBe('done')
    expect(hello(withQueue(0), r).screen).toBe('idle')
  })
})

describe('long reply pages (F2-7)', () => {
  const longText = 'Привет, Sam! Да, в четверг удобно — Latin words too. '.repeat(11).slice(0, 600)
  const withLong = (): AppState => {
    const s = run(
      initialState(),
      srv({
        type: 'hello',
        payload: {
          ...HELLO,
          status: status(),
          queue: [card('1', { preview: longText }), card('2')],
        },
      }),
      g('tap'),
      tick(APPROVE_GUARD_MS),
    ).s
    return s
  }
  const last = replyShownPages({ ...card('1'), preview: longText, actions: [] }).length - 1
  const page = (s: AppState): number => replyPageOf(s)
  const approves = (r: { fx: Effect[] }): boolean =>
    r.fx.some((f) => f.kind === 'decide' && f.decision === 'approve')

  it('has several pages', () => expect(last).toBeGreaterThan(1))
  const full = (s: AppState): AppState => run(s, g('tap')).s // длинный черновик: тап открывает «Показать целиком»
  it('tap before the end turns the page and does not approve', () => {
    expect(approves(run(withLong(), g('tap')))).toBe(false)
    let s = full(withLong())
    for (let i = 0; i < last; i++) {
      const r = run(s, g('tap'))
      expect(approves(r)).toBe(false)
      expect(page(r.s)).toBe(i + 1)
      s = r.s
    }
    expect(approves(run(s, g('tap')))).toBe(true)
  })
  it('in «Show whole» swipe moves pages and stays on the card; double tap leaves it, swipe goes on', () => {
    let s = full(withLong())
    s = run(s, g('swipe_down')).s
    expect(page(s)).toBe(1)
    expect(s.cardId).toBe('1')
    s = run(s, g('swipe_up')).s
    expect(page(s)).toBe(0)
    expect(run(s, g('swipe_up')).s.cardId).toBe('1')
    const end = run(s, ...Array.from({ length: last }, () => g('swipe_down'))).s
    expect(page(end)).toBe(last)
    expect(run(end, ...NEXT).s.cardId).toBe('1')
    expect(run(end, g('double_tap'), ...NEXT, g('swipe_down')).s.cardId).toBe('2') // у длинного 4 действия
  })
  it('a new version of the card starts from page 0', () => {
    const s = run(full(withLong()), g('swipe_down')).s
    const u = run(
      s,
      srv({ type: 'card.update', payload: card('1', { preview: longText, version: 2 }) }),
    ).s
    expect(page(u)).toBe(0)
  })
})

describe('long incoming pages before the reply (F2-8)', () => {
  const incoming = Array.from({ length: 10 }, (_, i) => `line ${i + 1}`).join('\n')
  const open = (): AppState =>
    run(
      initialState(),
      srv({
        type: 'hello',
        payload: { ...HELLO, status: status(), queue: [card('1', { incoming })] },
      }),
      g('tap'),
      tick(APPROVE_GUARD_MS),
    ).s
  const approves = (r: { fx: Effect[] }): boolean =>
    r.fx.some((f) => f.kind === 'decide' && f.decision === 'approve')

  it('a cut incoming does not hold the tap (the draft is what is sent); «Show whole» is in the menu', () => {
    const s = open()
    expect(approves(run(s, g('tap')))).toBe(true)
    expect(actsOf(s, card('1', { incoming }))).toContain('whole')
  })

  it('«Show whole» reads the incoming page by page; hello without incoming resets to page 0', () => {
    let s = run(open(), g('swipe_down'), g('swipe_down'), g('swipe_down'), g('tap')).s
    expect(fullOpen(s)).toBe(true)
    for (let i = 0; i < 3; i++) s = run(s, g('swipe_down')).s
    expect(replyPageOf(s)).toBe(3)
    const bare = card('1')
    s = run(s, srv({ type: 'hello', payload: { ...HELLO, status: status(), queue: [bare] } })).s
    expect(replyPageOf(s)).toBe(0)
    expect(fullOpen(s)).toBe(false)
  })
})

describe('Inbox by people (F2-9, S4)', () => {
  const queue = (): AppState =>
    run(
      initialState(),
      srv({
        type: 'hello',
        payload: {
          ...HELLO,
          status: status(),
          queue: [
            card('1', { from: 'Sam', gist: 'meeting on Thursday' }),
            card('2', { from: 'Client X', gist: 'waiting for the acts' }),
            card('3', { from: 'Sam', gist: 'second message' }),
            card('4', { from: 'Alina', gist: 'Saturday?' }),
          ],
        },
      }),
    ).s
  const people = (): AppState => run(queue(), g('tap'), menu('people')).s

  it('menu «By people» from the cards lists senders once, in queue order', () => {
    const s = people()
    expect(s.screen).toBe('people')
    expect(peopleOf(s)).toEqual([
      { from: 'Sam', gist: 'meeting on Thursday' },
      { from: 'Client X', gist: 'waiting for the acts' },
      { from: 'Alina', gist: 'Saturday?' },
    ])
  })

  it('tap opens only that person’s cards, in a row; double tap goes back to the list', () => {
    const a = run(people(), g('tap'))
    expect(a.s).toMatchObject({ screen: 'card', person: 'Sam' })
    expect(ids(a.s)).toEqual(['1', '3'])
    // двойной тап — назад к списку (не «Позже»); «Назад» есть и последним пунктом меню
    const b = run(a.s, g('double_tap'))
    expect(b.s).toMatchObject({ screen: 'people', person: null })
    expect(b.fx.some((e) => e.kind === 'decide')).toBe(false) // back, not «skip»
    const c = run(a.s, g('swipe_down'), g('swipe_down'), g('swipe_down'), g('tap'))
    expect(c.s).toMatchObject({ screen: 'people', person: null })
    expect(run(people(), g('swipe_down'), g('tap')).s.person).toBe('Client X')
  })

  it('after the last card of a person the list comes back, not the home screen', () => {
    const one = run(
      people(),
      g('swipe_down'),
      g('tap'),
      srv({ type: 'card.update', payload: card('2', { from: 'Client X', status: 'skipped' }) }),
    ).s
    expect(one.screen).toBe('people')
    expect(peopleOf(one).map((p) => p.from)).toEqual(['Sam', 'Alina'])
  })

  it('menu «By importance» returns to all cards; on S4 double tap goes home', () => {
    expect(run(people(), menu('importance')).s).toMatchObject({ screen: 'card', person: null })
    expect(run(people(), g('double_tap')).s.screen).toBe('idle')
  })
})
