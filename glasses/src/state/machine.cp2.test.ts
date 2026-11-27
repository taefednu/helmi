import { caps } from '../ui/screens/page'
import { describe, expect, it } from 'vitest'
import type { Card, Item, Receipt, ServerEvent } from '../api/types'
import { APPROVE_GUARD_MS, TIMERS } from '../config'
import { copy } from '../copy'
import { seed, seedAgentCards, seedAgents, seedItems, seedReceipts } from '../mocks/seed'
import { pageFor } from '../ui/screens'
import type { AppEvent, Effect } from './events'
import { readPages } from '../ui/reply'
import { currentCard, initialState, reduce, tilesOf, type AppState } from './machine'

const readPagesOf = (s: AppState): number => readPages(currentCard(s) as Card)

const NOW = new Date('2026-11-26T15:05:00+05:00')
const s0 = seed(NOW)
const agents = seedAgents(NOW)
const items = seedItems(NOW)
const [it0, it1] = items as [Item, Item]
const [alina, rustam] = seedAgentCards(NOW) as [Card, Card]

const tap: AppEvent = { kind: 'gesture', gesture: 'tap' }
const dbl: AppEvent = { kind: 'gesture', gesture: 'double_tap' }
const down: AppEvent = { kind: 'gesture', gesture: 'swipe_down' }
const guard: AppEvent = { kind: 'tick', elapsedMs: APPROVE_GUARD_MS }
const srv = (event: ServerEvent): AppEvent => ({ kind: 'server', event })

function run(events: AppEvent[], from: AppState = initialState('idle')) {
  let s = from
  const fx: Effect[] = []
  for (const e of events) {
    const r = reduce(structuredClone(s), e)
    s = r.state
    fx.push(...r.effects)
  }
  return { s, fx }
}
const hello = (over: Record<string, unknown> = {}): AppEvent =>
  srv({
    type: 'hello',
    payload: {
      status: s0.status,
      queue: [...s0.queue, alina, rustam],
      recent: [],
      now: NOW.toISOString(),
      agents,
      items,
      ...over,
    },
  })
const decides = (fx: Effect[]) => fx.filter((f) => f.kind === 'decide')
const hc = (s: AppState, name: string) => pageFor(s).containers.find((c) => c.name === name)

describe('CP2 server data', () => {
  it('hello carries agents and items; agents and item.upsert update them', () => {
    const a = run([hello()]).s
    expect(a.agents).toHaveLength(5)
    expect(a.items).toHaveLength(items.length)
    const b = run([srv({ type: 'agents', payload: { agents: agents.slice(0, 2) } })], a).s
    expect(b.agents).toHaveLength(2)
    const changed = { ...it0, state: 'done' as const }
    const c = run([srv({ type: 'item.upsert', payload: changed })], b).s
    expect(c.items.find((i) => i.id === changed.id)?.state).toBe('done')
    const added = { ...it0, id: 'new-one' }
    expect(run([srv({ type: 'item.upsert', payload: added })], c).s.items).toHaveLength(
      items.length + 1,
    )
  })

  it('a hello without agents (old backend) keeps the single Inbox tile from the queue', () => {
    const s = run([hello({ agents: undefined, items: undefined })]).s
    expect(tilesOf(s)).toHaveLength(1)
    expect(tilesOf(s)[0]).toMatchObject({ id: 'inbox', needs_you: s0.queue.length })
  })

  it('cards of other agents do not enter the Inbox review', () => {
    const s = run([hello(), tap]).s // первая плитка — Входящие
    expect(s.screen).toBe('card')
    expect(s.cardId).not.toBe(alina.id)
    expect(s.queue.some((c) => c.id === alina.id)).toBe(true)
  })
})

describe('S1 → agent', () => {
  it('tap on Inbox opens the card flow, on another tile the agent list S6 with its items', () => {
    expect(run([hello(), tap]).s.screen).toBe('card')
    const s = run([hello(), down, tap]).s
    expect(s).toMatchObject({ screen: 'agent', agentId: 'errands' })
  })

  it('F5-4: double tap on S1 shuts down; hold starts the voice command', () => {
    expect(run([hello(), dbl]).fx).toContainEqual({ kind: 'shutdown' })
    expect(run([hello(), { kind: 'gesture', gesture: 'long_press' }]).s.screen).toBe('listening')
  })

  it('swipe clamps at both ends of the tile list', () => {
    const s = run([hello(), ...Array(9).fill(down)]).s
    expect(s.tileIndex).toBe(3)
    expect(run([hello(), { kind: 'gesture', gesture: 'swipe_up' }]).s.tileIndex).toBe(0)
  })
})

/** S7 дела errands/needs_you: открыто на карточке Alina. */
const onAlina = (): AppState => run([hello(), down, tap, tap, guard]).s // S1 → Поручения (S6) → дело Alina (S7), защита от случайного тапа прошла

describe('S7 act (F6-2..F6-4 with server items)', () => {
  it('needs_you with a card: tap opens THAT card, never approves; the next tap sends it (S5), done returns to S6', () => {
    const s7 = onAlina()
    expect(s7).toMatchObject({ screen: 'item' })
    const open = run([tap], s7)
    expect(decides(open.fx)).toEqual([])
    expect(open.s).toMatchObject({ screen: 'card', cardId: alina.id, errandItem: it0.id })
    expect(hc(open.s, 'reply')?.content.replace(/\s+/g, ' ')).toContain(
      alina.preview.replace(/\s+/g, ' '),
    )
    expect(run([tap], open.s).fx).toEqual([]) // защита: карточку ещё не читали
    const a = run([guard, tap], open.s)
    expect(decides(a.fx)).toEqual([
      { kind: 'decide', cardId: alina.id, decision: 'approve', version: 1 },
    ])
    expect(a.s).toMatchObject({ screen: 'sending', cardId: alina.id, origin: 'item' })
    const done = run(
      [srv({ type: 'card.done', payload: { card_id: alina.id, summary: ['Sent to Alina'] } })],
      a.s,
    ).s
    expect(done.screen).toBe('done')
    expect(run([dbl], done).s.screen).toBe('agent') // назад к списку дел
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.doneMs }], done).s.screen).toBe('agent')
  })

  it('F4-2: tap inside the window → undo, the toast «Отменил, ничего не ушло», then S7 again', () => {
    const sending = run([tap, guard, tap], onAlina()).s
    const undoing = run([{ kind: 'tick', elapsedMs: 100 }], {
      ...sending,
      queue: sending.queue.map((c) => (c.id === alina.id ? { ...c, undo_ms: 5000 } : c)),
      undoLeftMs: 5000,
    }).s
    const u = run([tap], undoing)
    expect(u.fx).toEqual([{ kind: 'decide', cardId: alina.id, decision: 'undo', version: 1 }])
    const back = run([srv({ type: 'card.update', payload: { ...alina, version: 2 } })], u.s).s
    expect(back.screen).toBe('undone')
    expect(hc(back, 'title')?.content).toBe(copy.sending.undone)
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.toastMs - 1 }], back).s.screen).toBe('undone')
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.toastMs }], back).s).toMatchObject({
      screen: 'item',
      itemId: it0.id,
    })
  })

  it('the tap is ignored right after opening S7 (guard) and when the card is not on the client', () => {
    const fresh = run([hello(), down, tap, tap]).s
    expect(run([tap], fresh).s.screen).toBe('item')
    const noCard = run([tap], { ...onAlina(), queue: [] })
    expect(noCard.fx).toEqual([])
    expect(noCard.s).toMatchObject({ screen: 'item', acted: true })
    expect(hc(noCard.s, 'rest')?.content).toBe(copy.agent.hint.unavailable)
  })

  it('the open item is tracked by id: an upsert that reorders the list does not swap it', () => {
    const s7 = onAlina()
    const first = { ...it1 } // «Акты» (waiting) вдруг стал needs_you и встал выше в списке
    const s = run([srv({ type: 'item.upsert', payload: { ...first, state: 'needs_you' } })], s7).s
    expect(s.itemId).toBe(it0.id)
    expect(hc(s, 'hdr')?.content).toContain(caps('Alina'))
    expect(run([tap], s).s).toMatchObject({ screen: 'card', cardId: alina.id })
  })

  it('an item that disappears from the server sends S7 back to the list', () => {
    const s = run([{ kind: 'items', items: items.slice(1) }], onAlina()).s
    expect(s.screen).toBe('agent')
  })

  it('waiting item with ask and no card: tap sends item.act and waits in THINKING until item.upsert', () => {
    const s7 = run([hello(), down, tap, down, tap, guard]).s
    expect(hc(s7, 'hdr')?.content).toContain(caps('Client X'))
    const a = run([tap], s7)
    expect(a.fx).toEqual([{ kind: 'item_act', itemId: 'seed-item-errands-acts' }])
    expect(a.s).toMatchObject({ screen: 'thinking', actingItem: 'seed-item-errands-acts' })
    const withCard = { ...it1, state: 'needs_you' as const, card_id: alina.id }
    const b = run([srv({ type: 'item.upsert', payload: withCard })], a.s).s
    expect(b).toMatchObject({ screen: 'item', itemId: withCard.id, actingItem: null })
    expect(run([guard, tap], b).s).toMatchObject({ screen: 'card', cardId: alina.id }) // теперь тап открывает карточку
    const refused = run(
      [srv({ type: 'error', payload: { code: 'bad_request', message: 'x' } })],
      a.s,
    ).s
    expect(refused).toMatchObject({ screen: 'item', acted: true, actingItem: null })
    expect(run([{ kind: 'item_act_failed', itemId: withCard.id }], a.s).s).toMatchObject({
      screen: 'item',
      acted: true,
    })
  })

  it('failed item without a card and nothing to act on: the menu has no action, tap is «Say it differently»', () => {
    const noAsk = items.map((i) => ({
      ...i,
      state: 'failed' as const,
      ask: undefined,
      card_id: undefined,
    }))
    const s = run([hello({ items: noAsk }), down, tap, guard, tap, guard, tap]).s
    expect(s.screen).toBe('listening')
    expect(s.listening).toMatchObject({ via: 'menu', purpose: 'agent' })
  })
})

describe('F4-5 receipt (S8)', () => {
  const receipt: Receipt = seedReceipts(NOW)[0] as Receipt
  const onDone = (): AppState => run([hello(), down, tap, down, down, tap]).s // дело «Счёт от Sam»

  it('tap on a done item fetches the receipt: loading, then who, when, read and the full text', () => {
    const a = run([tap], onDone())
    expect(a.fx).toEqual([{ kind: 'fetch_receipt', id: receipt.id }])
    expect(a.s.screen).toBe('receipt')
    expect(hc(a.s, 'lines')?.content).toBe(copy.receipt.loading)
    const b = run([{ kind: 'receipt', receipt }], a.s).s
    expect(hc(b, 'title')?.content).toBe(
      copy.receipt.who('Sam', copy.idle.clock(new Date(receipt.at)), true),
    )
    expect(hc(b, 'title')?.content).toMatch(/Sam · \d\d:\d\d · read$/)
    expect(hc(b, 'lines')?.content.replace(/\n/g, ' ')).toContain('If something does not add up')
    expect(hc(b, 'hdr')?.content).toBe(caps(copy.receipt.header('Errands')))
  })

  it('S8 header takes the agent name from the dictionary, not from the tile', () => {
    const a = run([tap], onDone()).s
    const tiles = a.agents.map((x) => (x.id === 'errands' ? { ...x, name: 'Поручения' } : x))
    expect(hc({ ...a, agents: tiles }, 'hdr')?.content).toBe(caps(copy.receipt.header('Errands')))
  })

  it('unread receipt says «not read»; a missing one says so; double tap goes back to S7', () => {
    const a = run([tap], onDone()).s
    const unread = run([{ kind: 'receipt', receipt: { ...receipt, read: false } }], a).s
    expect(hc(unread, 'title')?.content.endsWith('not read')).toBe(true)
    const gone = run([{ kind: 'receipt_failed', id: receipt.id }], a).s
    expect(hc(gone, 'lines')?.content).toBe(copy.receipt.missing)
    expect(run([dbl], gone).s).toMatchObject({ screen: 'item', receipt: null })
  })

  it('a long receipt is shown in full, paged by swipe; a late answer for another receipt is dropped', () => {
    const long = { ...receipt, text: Array.from({ length: 80 }, (_, i) => `word${i}`).join(' ') }
    const a = run([tap, { kind: 'receipt', receipt: long }], onDone()).s
    const pages: string[] = []
    let s = a
    for (let i = 0; i < 10 && (i === 0 || s.receiptPage > 0 || i === 1); i++) {
      pages.push(hc(s, 'lines')?.content ?? '')
      const next = run([down], s).s
      if (next.receiptPage === s.receiptPage) break
      s = next
    }
    pages.push(hc(s, 'lines')?.content ?? '')
    expect(new Set(pages).size).toBeGreaterThan(1)
    expect(pages.join(' ').split(/\s+/).filter(Boolean)).toContain('word79')
    expect(
      run([{ kind: 'receipt', receipt: { ...receipt, id: 'other' } }], onDone()).s.receipt,
    ).toBe(null)
  })
})

describe('retry (card.failed.retry)', () => {
  const sent = (): AppState => {
    const s = run([hello(), tap, guard, tap]).s // approve первой карточки Входящих
    return s
  }

  it('failed with retry waits for the tap, shows «Повторить?», tap sends decision retry', () => {
    const s = sent()
    const id = s.cardId as string
    const f = run(
      [
        srv({
          type: 'card.failed',
          payload: { card_id: id, error: 'Telegram is offline', retry: true },
        }),
      ],
      s,
    ).s
    expect(f.screen).toBe('failed')
    expect(hc(f, 'lines')?.content).toContain(copy.failed.retry)
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.failedMs * 5 }], f).s.screen).toBe('failed')
    const r = run([tap], f)
    const version = f.queue.find((c) => c.id === id)?.version as number
    expect(decides(r.fx)).toEqual([{ kind: 'decide', cardId: id, decision: 'retry', version }])
    expect(r.s).toMatchObject({ screen: 'sending', cardId: id, retryId: null })
    // сервер ведёт карточку через окно отмены: approved с undo_ms
    const ack = run(
      [
        srv({
          type: 'card.update',
          payload: {
            ...(f.queue.find((c) => c.id === id) as Card),
            status: 'approved',
            version: version + 1,
            undo_ms: 5000,
          },
        }),
      ],
      r.s,
    ).s
    expect([ack.screen, ack.undoLeftMs]).toEqual(['sending', 5000])
  })

  it('hello.recent with retry after a reconnect keeps the failure retryable (version from the server)', () => {
    const s = sent()
    const id = s.cardId as string
    const f = run(
      [
        { kind: 'connection', up: false },
        { kind: 'connection', up: true },
        hello({
          queue: [],
          recent: [
            {
              card_id: id,
              ok: false,
              summary: [],
              error: 'Telegram offline',
              version: 7,
              retry: true,
            },
          ],
        }),
      ],
      s,
    )
    expect(f.s).toMatchObject({ screen: 'failed', retryId: id })
    expect(hc(f.s, 'lines')?.content).toContain(copy.failed.retry)
    expect(decides(run([tap], f.s).fx)).toEqual([
      { kind: 'decide', cardId: id, decision: 'retry', version: 7 },
    ])
  })

  it('failed without retry still closes by itself and a tap does nothing', () => {
    const s = sent()
    const f = run(
      [srv({ type: 'card.failed', payload: { card_id: s.cardId as string, error: 'x' } })],
      s,
    ).s
    expect(run([tap], f).fx).toEqual([])
    expect(hc(f, 'lines')?.content).not.toContain(copy.failed.retry)
    expect(run([{ kind: 'tick', elapsedMs: TIMERS.failedMs }], f).s.screen).not.toBe('failed')
  })

  it('a retry that did not reach the server: card is failed again and FAILED says «not sent»', () => {
    const s = sent()
    const id = s.cardId as string
    const f = run(
      [srv({ type: 'card.failed', payload: { card_id: id, error: 'x', retry: true } })],
      s,
    ).s
    const r = run([tap, { kind: 'decide_failed', cardId: id, decision: 'retry' }], f).s
    expect(r.screen).toBe('failed')
    expect(r.queue.find((c) => c.id === id)?.status).toBe('failed')
    expect(r.failureText).toBe(copy.failed.notSent)
  })

  it('failed item with a failed card on S7: the action is retry; double tap on FAILED returns to S6', () => {
    const failedCard: Card = { ...rustam, status: 'failed', version: 3 }
    const s = run([
      hello({ queue: [failedCard] }),
      down,
      down,
      tap, // «Ещё 3»
      tap, // Клиенты
      down,
      tap,
      guard, // Клиенты → второе дело «Счёт для Madina»
    ]).s
    const withCard = {
      ...s,
      items: s.items.map((i) =>
        i.id === 'seed-item-clients-invoice' ? { ...i, card_id: rustam.id } : i,
      ),
    }
    expect(hc(withCard, 'hdr')?.content).toContain(caps('Madina'))
    // Сервер не обещал повтор (retry не пришёл): тап не шлёт retry, а напоминает по вопросу дела.
    const plain = run([tap], withCard)
    expect(decides(plain.fx)).toEqual([])
    const r = run([tap], { ...withCard, retryIds: [rustam.id] })
    expect(decides(r.fx)).toEqual([
      { kind: 'decide', cardId: rustam.id, decision: 'retry', version: 3 },
    ])
    expect(r.s).toMatchObject({ screen: 'sending', origin: 'item' })
  })

  it('card.failed with retry:true is remembered even when S7 is on screen', () => {
    const s = run([
      hello(),
      srv({ type: 'card.failed', payload: { card_id: 'x', error: 'e', retry: true } }),
    ]).s
    expect(s.retryIds).toEqual(['x'])
    const no = run([hello(), srv({ type: 'card.failed', payload: { card_id: 'x', error: 'e' } })]).s
    expect(no.retryIds).toEqual([])
  })
})

describe('S7 → card of the errand (approve only after the text)', () => {
  const long = (c: Card): Card => ({
    ...c,
    preview: Array.from({ length: 60 }, (_, i) => `слово${i}`).join(' '),
  })
  const onLong = (): AppState =>
    run([hello({ queue: [...s0.queue, long(alina), rustam] }), down, tap, tap, guard, tap, guard]).s

  it('a long text is read page by page; a tap before the end pages, only the last one sends', () => {
    let s = onLong()
    expect(s).toMatchObject({ screen: 'card', errandItem: it0.id })
    expect(hc(s, 'hint')?.content).toBe(copy.card.hintMore(1, readPagesOf(s)))
    let sends = 0
    for (let i = 0; i < 30 && s.screen === 'card'; i++) {
      const r = run([tap], s)
      sends += decides(r.fx).length
      if (r.s.screen === 'card') expect(decides(r.fx)).toEqual([])
      s = r.s
    }
    expect(sends).toBe(1)
    expect(s).toMatchObject({ screen: 'sending', origin: 'item', cardId: alina.id })
  })

  it('double tap goes back to S7 (does not skip the card)', () => {
    const r = run([dbl], onLong())
    expect(r.s).toMatchObject({ screen: 'item', itemId: it0.id, errandItem: null })
    expect(r.fx).toEqual([])
  })

  it('item.upsert that changes the card mid-view restarts the guard and the page', () => {
    const s = run([down], onLong()).s
    expect(s.guardMs).toBe(APPROVE_GUARD_MS)
    const other = long(rustam)
    const r = run([srv({ type: 'item.upsert', payload: { ...it0, card_id: other.id } })], s).s
    expect(r).toMatchObject({ screen: 'card', cardId: other.id, guardMs: 0 })
    expect(run([tap], r).fx).toEqual([])
    const asked = run(
      [srv({ type: 'item.upsert', payload: { ...it0, ask: 'Другой вопрос?' } })],
      s,
    ).s
    expect(asked.guardMs).toBe(0) // тот же текст, новый вопрос агента
  })

  it('the card closed on the server sends the view back to S7', () => {
    const r = run(
      [srv({ type: 'card.update', payload: { ...long(alina), status: 'skipped' } })],
      onLong(),
    ).s
    expect(r).toMatchObject({ screen: 'item', itemId: it0.id })
  })
})
