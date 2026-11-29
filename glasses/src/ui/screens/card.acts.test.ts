import { ImageRawDataUpdateResult } from '@evenrealities/even_hub_sdk'
import { afterEach, describe, expect, it } from 'vitest'
import { APPROVE_GUARD_MS } from '../../config'
import { config } from '../../config'
import { copy, setLang } from '../../copy'
import type { AppEvent } from '../../state/events'
import { actOf, fullOpen, initialState, reduce, type AppState } from '../../state/machine'
import { mk } from '../fixtures'
import { createRenderer, type RenderBridge } from '../render'
import { cardScreen } from './card'
import { SEL_BORDER, menuRow, textPx } from './page'
import { pageFor } from './index'

/**
 * S2' (glasses-ux-v3 §0.3): меню действий всегда активно; свайп двигает рамку, за краем меню — соседняя карточка,
 * тап выполняет, двойной тап — «Позже» (у карточки из списка людей — назад); длинный черновик — «Показать целиком».
 */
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
const errand = { id: 'i1', card_id: 'c1', agent_id: 'errands', state: 'needs_you' } as never
const decides = (fx: { kind: string }[]) => fx.filter((f) => f.kind === 'decide')
const LONG = 'Sure, I will send the link in the morning and call you after lunch. '.repeat(4)
const longCard = (i = 1) =>
  mk(i, {
    long: true,
    preview: LONG,
    actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Sam', text: LONG }],
  })

describe("S2': gestures", () => {
  it('swipe moves the frame without a double tap; past the menu edge it goes to the neighbour card', () => {
    let s = open()
    expect([s.cardId, actOf(s)]).toEqual(['c1', 0])
    s = run(s, g('swipe_down')).s
    expect([s.cardId, actOf(s)]).toEqual(['c1', 1]) // рамка на «Сказать иначе»
    s = run(s, g('swipe_down'), g('swipe_down')).s
    expect([s.cardId, actOf(s)]).toEqual(['c2', 0]) // «Позже» была последней: следующая карточка, рамка на первом
    // у последней карточки на последнем действии рамка стоит, прыжков нет
    expect(run(s, ...Array(5).fill(g('swipe_down'))).s).toMatchObject({ cardId: 'c2', actIndex: 2 })
    s = run(s, g('swipe_up')).s
    expect([s.cardId, actOf(s)]).toEqual(['c1', 0]) // с первого действия — назад к c1, рамка на первом
    expect(run(s, g('swipe_up')).s).toMatchObject({ cardId: 'c1' }) // края очереди: стоит
  })

  it('tap sends the main action: approve, 5 s window (screen sending)', () => {
    const r = run(open(), g('tap'))
    expect(decides(r.fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'approve', version: 1 },
    ])
    expect(r.s.screen).toBe('sending')
  })

  it('swipe moves the choice inside the menu, not the cards; it stops before the card changes', () => {
    let s = open()
    s = run(s, g('swipe_down')).s
    expect([actOf(s), s.cardId]).toEqual([1, 'c1'])
    s = run(s, g('swipe_down')).s
    expect(actOf(s)).toBe(2) // «Show whole» нет у короткого: край меню
    s = run(s, g('swipe_up')).s
    expect(actOf(s)).toBe(1)
  })

  it('double tap is «Later»: skips the card, nothing is sent', () => {
    const r = run(open(), g('double_tap'))
    expect(decides(r.fx)).toEqual([{ kind: 'decide', cardId: 'c1', decision: 'skip', version: 1 }])
    expect(r.s.cardId).toBe('c2')
  })

  it('in the menu: Send approves, «Say it differently» starts the voice edit, Later skips', () => {
    const m = open([mk(1), mk(2)])
    expect(decides(run(m, g('tap')).fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'approve', version: 1 },
    ])
    const say = run(m, g('swipe_down'), g('tap'))
    expect(say.s.screen).toBe('listening')
    expect(say.s.listening).toMatchObject({ via: 'menu', purpose: 'edit' })
    expect(say.fx).toContainEqual({ kind: 'mic', on: true, purpose: 'edit', cardId: 'c1' })
    const later = run(m, g('swipe_down'), g('swipe_down'), g('tap'))
    expect(decides(later.fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'skip', version: 1 },
    ])
    expect(later.s.cardId).toBe('c2')
  })

  it('the choice resets when the card changes (new version)', () => {
    const m = run(open(), g('swipe_down')).s
    const next = { ...m, queue: m.queue.map((c) => (c.id === 'c1' ? { ...c, version: 2 } : c)) }
    expect(actOf(next)).toBe(0)
  })

  it('hold still dictates', () => {
    expect(run(open(), g('long_press')).s.screen).toBe('listening')
  })

  it('a card from the people list: «Back» is the last menu item (double tap goes back too)', () => {
    const m = open([mk(1)], { person: 'Sam' })
    expect(run(m, g('swipe_down'), g('swipe_down'), g('swipe_down'), g('tap')).s).toMatchObject({
      screen: 'people',
      person: null,
    })
    expect(run(m, g('double_tap')).s).toMatchObject({ screen: 'people', person: null })
  })

  it('no menu on an errand card, on «paused» catch-up and on a card that is not pending: old gestures', () => {
    const e = open([mk(1)], { errandItem: 'i1', items: [errand] })
    expect(decides(run(e, g('tap')).fx)[0]).toMatchObject({ decision: 'approve' })
    expect(run(e, g('double_tap')).s.screen).toBe('item')
    expect(by(open([mk(1, { source: 'catch_up' })])).sel).toBeUndefined()
    expect(by(open([mk(1, { status: 'approved' })])).sel).toBeUndefined()
  })
})

describe("S2': a long draft is never sent unseen (spec-v2 §0.3)", () => {
  it('tap opens «Show whole»; taps turn pages; the tap on the last page sends; double tap goes back', () => {
    const s = open([longCard()])
    const r = run(s, g('tap'))
    expect(decides(r.fx)).toEqual([])
    expect(fullOpen(r.s)).toBe(true)
    let f = r.s
    let taps = 0
    while (decides(run(f, g('tap')).fx).length === 0) {
      f = run(f, g('tap')).s
      expect(++taps).toBeLessThan(20)
    }
    expect(taps).toBeGreaterThan(0)
    expect(run(f, g('tap')).s.screen).toBe('sending')
    expect(fullOpen(run(r.s, g('double_tap')).s)).toBe(false)
  })

  it('swipe in «Show whole» turns pages and does not leave the card', () => {
    const f = run(open([longCard(), mk(2)]), g('tap')).s
    const p = run(f, g('swipe_down')).s
    expect([p.cardId, p.replyPage]).toEqual(['c1', 1])
    expect(run(p, g('swipe_up')).s.replyPage).toBe(0)
  })

  it('a draft over 3 lines counts as long even if the backend did not say so', () => {
    const c = mk(1, {
      preview: LONG,
      actions: [{ kind: 'tg.send_message', chat_id: '1', chat_title: 'Sam', text: LONG }],
    })
    const r = run(open([c]), g('tap'))
    expect(decides(r.fx)).toEqual([])
    expect(fullOpen(r.s)).toBe(true)
  })

  it('menu «Send» on a long draft also shows it whole first; «Show whole» is in the menu', () => {
    const m = open([longCard()])
    expect(by(m).rest?.content).toContain(copy.card.act.later)
    expect(fullOpen(run(m, g('tap')).s)).toBe(true)
    const w = run(m, g('swipe_down'), g('swipe_down'), g('swipe_down'), g('tap')).s
    expect(fullOpen(w)).toBe(true)
  })

  it('compact view: the draft is cut to 3 lines with «…», the column stays inside the screen', () => {
    const p = cardScreen(open([longCard()]), NOW)
    const reply = p.containers.find((c) => c.name === 'reply')
    expect(reply?.content.split('\n').length).toBeLessThanOrEqual(3)
    expect(reply?.content.endsWith('…')).toBe(true)
  })
})

describe("S2': the menu row", () => {
  it('selected item in a frame (▶, bright, captures input), the others dim to its right', () => {
    const p = cardScreen(open(), NOW)
    const sel = p.containers.find((c) => c.name === 'sel')
    expect(sel).toMatchObject({ capture: true, brightness: 4, borderWidth: SEL_BORDER })
    expect(sel?.content).toBe(copy.card.pick(copy.card.act.send))
    const rest = p.containers.find((c) => c.name === 'rest')
    expect(rest?.content).toBe([copy.card.act.edit, copy.card.act.later].join(copy.card.gapWide))
    expect(rest?.brightness).toBe(3)
    expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
  })

  it('moving the choice only swaps the texts (rotation); the frame stays where it is', () => {
    const a = by(open())
    const b = by(run(open(), g('swipe_down')).s)
    expect(b.sel?.content).toBe(copy.card.pick(copy.card.act.edit))
    expect(b.rest?.content).toBe([copy.card.act.later, copy.card.act.send].join(copy.card.gapWide))
    for (const k of ['x', 'y', 'w', 'h', 'borderWidth'] as const)
      expect(b.sel?.[k]).toBe(a.sel?.[k])
  })

  it('a card without a send (calendar) says «Do it», not «Send»', () => {
    const cal = mk(1, { actions: [{ kind: 'cal.create_event' } as never] })
    expect(by(open([cal])).sel?.content).toBe(copy.card.pick(copy.card.act.do))
  })
})

describe("S2': character and layout (ux-v3 §1)", () => {
  const SHAPES = {
    short: mk(1),
    long: longCard(),
    translated: mk(1, {
      incoming: 'Bugun kechqurun uchrashamizmi?',
      translation: 'Shall we meet this evening?',
      thread_lang: 'uz',
      preview: '«Ha, albatta!»',
      reply_translation: 'Yes, of course!',
      actions: [
        { kind: 'tg.send_message', chat_id: '1', chat_title: 'Sam', text: '«Ha, albatta!»' },
      ],
    }),
  }
  it.each(Object.entries(SHAPES))(
    '%s: 128×128 at (12, 12), the column starts at x=156, one input, images <= 4',
    (_, c) => {
      const p = pageFor(open([c]))
      expect(p.images).toHaveLength(1) // только персонаж
      expect(p.images?.[0]).toMatchObject({
        w: 128,
        h: 128,
        x: 12,
        y: 12,
        character: { size: 128 },
      })
      expect((p.images ?? []).length).toBeLessThanOrEqual(4)
      expect(p.containers.filter((x) => x.capture)).toHaveLength(1)
      expect(p.containers.length).toBeLessThanOrEqual(8)
      for (const x of p.containers) {
        if (x.name === 'cname') {
          expect(x.y).toBeGreaterThanOrEqual(12 + 128) // имя — под картинкой
          continue
        }
        // меню действий — строка внизу экрана от x=12 (эталон ux-v3), правее 564 не выходит
        if (x.name === 'sel' || x.name === 'rest') {
          expect(x.x).toBeGreaterThanOrEqual(12)
          expect(x.x + x.w, x.name).toBeLessThanOrEqual(564)
          continue
        }
        // ничего не заходит под картинку и к левому краю
        expect(x.x, x.name).toBeGreaterThanOrEqual(156)
        expect(x.x + x.w, x.name).toBeLessThanOrEqual(576)
        expect(x.y + x.h, x.name).toBeLessThanOrEqual(288)
      }
    },
  )

  it('F33: the translated incoming + dim «translated from Uzbek»; the draft bright, its translation dim «= …»', () => {
    const p = by(open([SHAPES.translated]))
    expect(p.msg?.content.replace('\n', ' ')).toBe('Sam: Shall we meet this evening?')
    expect(p.note).toMatchObject({ content: copy.card.translated.note('uz'), brightness: 1 })
    expect(p.reply).toMatchObject({ content: copy.card.reply('«Ha, albatta!»'), brightness: 3 })
    expect(p.trn).toMatchObject({
      content: copy.card.translated.draft('Yes, of course!'),
      brightness: 1,
    })
    expect(p.msg?.brightness).toBe(4)
    expect(p.hdr?.brightness).toBe(2)
  })

  it('blocks stack without gaps: each starts where the previous ends', () => {
    const p = cardScreen(open([SHAPES.translated]), NOW).containers
    const col = ['msg', 'note', 'reply', 'trn'].map((n) => p.find((c) => c.name === n))
    for (let i = 1; i < col.length; i++)
      expect(col[i]?.y).toBe((col[i - 1]?.y ?? 0) + (col[i - 1]?.h ?? 0) - 8) // блоки сетки: шаг 27, поля 4+4
    expect(p.find((c) => c.name === 'hdr')?.brightness).toBe(2)
  })

  it('only the original is sent: the effect carries the version, the translation never reaches the action', () => {
    const r = run(open([SHAPES.translated]), g('tap'))
    expect(decides(r.fx)).toEqual([
      { kind: 'decide', cardId: 'c1', decision: 'approve', version: 1 },
    ])
  })
})

describe('F31-4: paging and moving the choice never resend the character', () => {
  it('0 image sends and 0 rebuilds when the choice moves', async () => {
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
    let s = open([longCard(1), mk(2)])
    const r = createRenderer(bridge)
    await r.render(s)
    expect(calls).toEqual(['create', 'image']) // персонаж
    calls.length = 0
    for (const gest of [
      'swipe_down',
      'swipe_down',
      'swipe_down',
      'swipe_up',
      'swipe_up',
    ] as const) {
      s = run(s, g(gest)).s
      await r.render(s)
    }
    expect(calls.length).toBeGreaterThan(0)
    expect(calls.filter((c) => c !== 'upgrade')).toEqual([])
  })

  it('swiping between cards of one shape does not resend either', async () => {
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
    let s = open([mk(1), mk(2), mk(3)])
    const r = createRenderer(bridge)
    await r.render(s)
    calls.length = 0
    for (const gest of ['swipe_down', 'swipe_down', 'swipe_up'] as const) {
      s = run(s, g(gest)).s
      await r.render(s)
    }
    expect(calls.filter((c) => c !== 'upgrade')).toEqual([])
  })
})

describe("S2': the menu row (no scroll, every item visible)", () => {
  afterEach(() => setLang(config.lang))
  const ACTS: Record<string, string[]> = {
    three: ['send', 'edit', 'later'],
    four: ['send', 'edit', 'later', 'whole'],
    five: ['send', 'edit', 'later', 'whole', 'back'],
  }
  it.each(['en', 'ru'] as const)('%s: all labels fit one line inside 12…564, no scroll', (lang) => {
    setLang(lang)
    for (const keys of Object.values(ACTS)) {
      const labels = keys.map((k) => copy.card.act[k as keyof typeof copy.card.act])
      for (let at = 0; at < labels.length; at++) {
        const [sel, rest] = menuRow(labels, at, 244, 12, 564)
        if (!sel || !rest) throw new Error('no menu')
        expect(sel.x).toBeGreaterThanOrEqual(12)
        expect(rest.x + rest.w).toBeLessThanOrEqual(564)
        expect(sel.x + sel.w).toBeLessThanOrEqual(rest.x)
        // все пункты на экране: выбранный в рамке, остальные в `rest`
        const shown = [
          sel.content.replace(copy.card.pick(''), ''),
          ...rest.content.split(copy.card.gap),
        ]
        expect(shown.sort()).toEqual([...labels].sort())
        // одна строка по ширине и высоте: иначе полоса прокрутки (и первый свайп уходит в неё)
        for (const c of [sel, rest]) {
          expect(
            textPx(c.content) + 2 * c.padding,
            `${lang} ${labels[at]} ${c.name}`,
          ).toBeLessThanOrEqual(c.w)
          expect(c.h - 2 * c.padding - 2 * (c.borderWidth ?? 0), c.name).toBeGreaterThanOrEqual(30)
        }
      }
    }
  })

  it('every swipe moves the choice: 1 → 2 → 3 → 4, then the next card; swipe up comes back', () => {
    let s = open([longCard(1), mk(2)])
    const seen = [actOf(s)]
    for (let i = 0; i < 4; i++) {
      s = run(s, g('swipe_down')).s
      seen.push(actOf(s))
    }
    expect(seen).toEqual([0, 1, 2, 3, 0]) // пятый свайп ушёл на c2 (рамка на первом)
    expect(s.cardId).toBe('c2')
    for (let i = 0; i < 2; i++) {
      s = run(s, g('swipe_up')).s
      seen.push(actOf(s))
    }
    expect([seen.slice(5), s.cardId]).toEqual([[0, 0], 'c1'])
  })
})

describe("S2': a foreign-language incoming (F33)", () => {
  afterEach(() => setLang(config.lang))
  const foreign = (over = {}) =>
    mk(1, {
      incoming: 'Juma kuni uchrashamizmi? Yuborgan havolani ertalab ko‘raman, rahmat.',
      translation:
        'Shall we meet on Friday? I will look at the link you sent in the morning, thanks.',
      thread_lang: 'uz',
      preview: '«Ha, juma kuni 15:00 menga qulay. Havolani kutaman, rahmat!»',
      reply_translation: 'Yes, Friday at 3 pm works for me. I will wait for the link, thanks!',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '1',
          chat_title: 'Dilshod',
          text: '«Ha, juma kuni 15:00 menga qulay. Havolani kutaman, rahmat!»',
        },
      ],
      ...over,
    })

  it('the translation is the main text (not squeezed to one line), the footnote is dim', () => {
    const p = by(open([foreign()]))
    expect(p.msg?.content.replace(/\n/g, ' ')).toContain('Shall we meet on Friday?')
    expect(p.msg?.content.split('\n').length).toBeGreaterThanOrEqual(2)
    expect(p.msg?.brightness).toBe(4)
    expect(p.note).toMatchObject({ content: copy.card.translated.note('uz'), brightness: 1 })
  })

  it('the draft translation is never cut with an ellipsis: whole (<= 2 dim lines) or left to «Show whole»', () => {
    const p = by(open([foreign()]))
    expect(p.trn?.content ?? '').not.toContain('…')
    expect((p.trn?.content ?? '').split('\n').length).toBeLessThanOrEqual(2)
    // не показан перевод — «Показать целиком» есть в меню
    if (!p.trn) expect(actsOfMenu(open([foreign()]))).toContain(copy.card.act.whole)
    const short = by(open([foreign({ reply_translation: 'Yes, ok.' })]))
    expect(short.trn?.content).toBe(copy.card.translated.draft('Yes, ok.'))
  })

  it('the column never overflows 7 lines', () => {
    const p = cardScreen(open([foreign()]), NOW).containers
    const n = ['msg', 'note', 'reply', 'trn'].reduce(
      (a, k) => a + (p.find((c) => c.name === k)?.content.split('\n').length ?? 0),
      0,
    )
    expect(n).toBeLessThanOrEqual(7)
  })
})

const actsOfMenu = (s: AppState): string => by(s).sel?.content + ' ' + by(s).rest?.content
