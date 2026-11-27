import { ImageRawDataUpdateResult } from '@evenrealities/even_hub_sdk'
import { describe, expect, it } from 'vitest'
import { APPROVE_GUARD_MS } from '../../config'
import { copy } from '../../copy'
import type { AppEvent } from '../../state/events'
import { actOf, initialState, reduce, replyDone, type AppState } from '../../state/machine'
import { mk } from '../fixtures'
import { createRenderer, type RenderBridge } from '../render'
import { cardScreen } from './card'
import { pageFor } from './index'

/** S2' (glasses-ux-v3, F31-2/F31-4): персонаж слева, колонка текста, меню действий в одну строку. */
const NOW = new Date('2026-11-26T15:05:00+05:00')
const g = (gesture: 'tap' | 'swipe_up' | 'swipe_down' | 'long_press' | 'double_tap'): AppEvent => ({
  kind: 'gesture',
  gesture,
})
function run(s: AppState, ...events: AppEvent[]) {
  const fx: { kind: string; [k: string]: unknown }[] = []
  for (const e of events) {
    const r = reduce(s, e)
    s = r.state
    fx.push(...r.effects)
  }
  return { s, fx }
}
const open = (queue = [mk(1), mk(2)], over: Partial<AppState> = {}): AppState =>
  run(
    { ...initialState(), screen: 'card', queue, cardId: queue[0]?.id ?? null, index: 0, ...over },
    { kind: 'tick', elapsedMs: APPROVE_GUARD_MS },
  ).s
const by = (s: AppState) =>
  Object.fromEntries(cardScreen(s, NOW).containers.map((c) => [c.name, c]))
const acts = (s: AppState): string => by(s).acts?.content ?? ''
const errand = { id: 'i1', card_id: 'c1', agent_id: 'errands', state: 'needs_you' } as never
const decides = (fx: { kind: string }[]) => fx.filter((f) => f.kind === 'decide')

describe("S2': the actions menu", () => {
  it('row «▶ Send / Say it differently / Later»: ▶ follows the choice once the reply is read', () => {
    let s = open()
    expect(acts(s)).toBe(copy.card.actRow(0, true))
    expect(acts(s).startsWith('▶ ')).toBe(true)
    s = run(s, g('swipe_down')).s
    expect([actOf(s), acts(s)]).toEqual([1, copy.card.actRow(1, true)])
    s = run(s, g('swipe_down')).s
    expect(acts(s)).toBe(copy.card.actRow(2, true))
    // край меню — дальше к соседней карточке, выбор у неё снова на «Отправить»
    s = run(s, g('swipe_down')).s
    expect([s.cardId, actOf(s)]).toEqual(['c2', 0])
    s = run(s, g('swipe_down'), g('swipe_up')).s
    expect([s.cardId, actOf(s)]).toEqual(['c2', 0])
    expect(run(s, g('swipe_up')).s.cardId).toBe('c1')
  })

  it('before the reply is read to the end there is no ▶ and a tap turns the page', () => {
    const long = mk(1, { incoming: Array.from({ length: 10 }, (_, i) => `line ${i}`).join('\n') })
    const s = open([long])
    expect(replyDone(s)).toBe(false)
    expect(acts(s)).not.toContain('▶')
    const r = run(s, g('tap'))
    expect(decides(r.fx)).toEqual([])
    expect(r.s.screen).toBe('card')
  })

  it('tap: Send approves, «Say it differently» starts the voice edit (tap ends it), Later skips', () => {
    const s = open([mk(1), mk(2)])
    expect(decides(run(s, g('tap')).fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'approve', version: 1 },
    ])
    const say = run(s, g('swipe_down'), g('tap'))
    expect(say.s.screen).toBe('listening')
    expect(say.s.listening).toMatchObject({ via: 'menu', purpose: 'edit' })
    expect(say.fx).toContainEqual({ kind: 'mic', on: true, purpose: 'edit', cardId: 'c1' })
    const later = run(s, g('swipe_down'), g('swipe_down'), g('tap'))
    expect(decides(later.fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'skip', version: 1 },
    ])
    expect(later.s.cardId).toBe('c2')
  })

  it('hold still dictates and double tap still skips (old gestures stay)', () => {
    const s = open()
    expect(run(s, g('long_press')).s.screen).toBe('listening')
    expect(decides(run(s, g('double_tap')).fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'skip', version: 1 },
    ])
  })

  it('a card without a send (calendar) says «Do it», not «Send»', () => {
    const cal = mk(1, { actions: [{ kind: 'cal.create_event' } as never] })
    expect(acts(open([cal]))).toBe(copy.card.actRow(0, false))
    expect(copy.card.actRow(0, false)).not.toBe(copy.card.actRow(0, true))
  })

  it('no menu on an errand card, on «paused» catch-up and on a card that is not pending', () => {
    expect(acts(open([mk(1)], { errandItem: 'i1', items: [errand] }))).toBe('')
    expect(acts(open([mk(1, { source: 'catch_up' })]))).toBe('')
    expect(acts(open([mk(1, { status: 'approved' })]))).toBe('')
  })

  it('errand card keeps its gestures: swipe does not move a menu, tap says «yes»', () => {
    const s = open([mk(1)], { errandItem: 'i1', items: [errand] })
    expect(actOf(run(s, g('swipe_down')).s)).toBe(0)
    expect(decides(run(s, g('tap')).fx)[0]).toMatchObject({ decision: 'approve' })
  })

  it('the hint says «Swipe — choose · Tap — do it» once everything is read', () => {
    expect(by(open()).hint?.content).toBe(copy.card.hintAct)
  })
})

describe("S2': character and images (F31-3)", () => {
  it('one character 128×128 on the left, at most 4 images, one input', () => {
    const p = pageFor(open())
    expect(p.images).toHaveLength(1)
    expect(p.images?.[0]).toMatchObject({ w: 128, h: 128, x: 4, character: { size: 128 } })
    expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
  })
})

describe('F31-4: paging and moving the choice never resend the character', () => {
  it('0 image sends and 0 rebuilds after the first render', async () => {
    const calls: string[] = []
    const bridge: RenderBridge = {
      createStartUpPageContainer: () => (calls.push('create'), Promise.resolve(0 as never)),
      rebuildPageContainer: () => (calls.push('rebuild'), Promise.resolve(true)),
      textContainerUpgrade: () => (calls.push('upgrade'), Promise.resolve(true)),
      updateImageRawData: () => (
        calls.push('image'),
        Promise.resolve(ImageRawDataUpdateResult.success)
      ),
    }
    const long = mk(1, {
      incoming: Array.from({ length: 10 }, (_, i) => `line ${i}`).join('\n'),
      preview: 'Sure '.repeat(60),
      actions: [
        { kind: 'tg.send_message', chat_id: '1', chat_title: 'Amal', text: 'Sure '.repeat(60) },
      ],
    })
    let s = open([long, mk(2)])
    const r = createRenderer(bridge)
    await r.render(s)
    expect(calls).toEqual(['create', 'image'])
    calls.length = 0
    // листаем до конца, ходим по меню, уходим к соседней карточке и назад
    for (let i = 0; i < 14; i++) {
      s = run(s, g('swipe_down')).s
      await r.render(s)
    }
    for (let i = 0; i < 6; i++) {
      s = run(s, g('swipe_up')).s
      await r.render(s)
    }
    expect(calls.length).toBeGreaterThan(0)
    expect(calls.filter((c) => c !== 'upgrade')).toEqual([])
  })
})
