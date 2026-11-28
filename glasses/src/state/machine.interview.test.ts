import { ImageRawDataUpdateResult } from '@evenrealities/even_hub_sdk'
import { describe, expect, it } from 'vitest'
import type { AgentDraft } from '../api/types'
import { copy, setLang } from '../copy'
import { seedAgentDraft } from '../mocks/seed'
import { createRenderer, type RenderBridge } from '../ui/render'
import { pageFor } from '../ui/screens'
import type { AppEvent } from './events'
import { askRows, initialState, reduce, type AppState } from './machine'

/** S11' (F30-2/F30-3, glasses-ux-v3): вопросы анкеты на очках, «Хватит, делай», «Остальное додумаю». */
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
const q = (n: number): AgentDraft['questions'] =>
  Array.from({ length: n }, (_, i) => ({
    text: `Question ${i + 1}?`,
    options: [{ label: `A${i}` }, { label: `B${i}` }],
  }))
/** Черновик приходит ответом на диктовку на главном: THINKING с контекстом 'home'. */
const withDraft = (questions: AgentDraft['questions'], extra: Partial<AgentDraft> = {}) => {
  const d = { ...seedAgentDraft(), questions, ...extra }
  const thinking: AppState = {
    ...initialState(),
    screen: 'thinking',
    ctx: { context: 'home', returnTo: 'idle' },
  }
  return run(thinking, { kind: 'server', event: { type: 'agent.draft', payload: d } as never }).s
}
const create = (fx: { kind: string }[]) => fx.filter((f) => f.kind === 'agent_create')
const body = (s: AppState) => pageFor(s).containers.find((c) => c.name === 'body')?.content

describe("S11': the questionnaire", () => {
  it('an old draft without questions goes straight to «Понял так»; tap hires with no answers', () => {
    const s = withDraft([])
    expect(s.interview?.step).toBe('sum')
    const r = run(s, g('tap'))
    expect(r.fx).toEqual([{ kind: 'agent_create', draftId: 'seed-draft' }])
    expect(r.s.screen).toBe('thinking')
  })

  it('two questions (old backend): pick an option, skip, then «Понял так»; answers go with agent.create', () => {
    let s = withDraft(q(2))
    expect(s.interview).toMatchObject({ step: 'ask', q: 0 })
    s = run(s, g('swipe_down'), g('tap')).s // B0
    expect(s.interview).toMatchObject({ step: 'ask', q: 1, cursor: 0 })
    s = run(s, g('swipe_down'), g('swipe_down'), g('tap')).s // «Пропустить»
    expect(s.interview?.step).toBe('sum') // 2 вопроса — без «остальное додумаю»
    const r = run(s, g('tap'))
    expect(create(r.fx)).toEqual([
      {
        kind: 'agent_create',
        draftId: 'seed-draft',
        answers: [
          { question: 0, option: 1 },
          { question: 1, option: null },
        ],
      },
    ])
  })

  it('five questions: after the 3rd answer «Остальное додумаю», tap goes on; 3 answers sent', () => {
    let s = withDraft(q(5))
    for (let i = 0; i < 3; i++) s = run(s, g('tap')).s
    expect(s.interview).toMatchObject({ step: 'rest', q: 3 })
    expect(
      pageFor(s)
        .containers.map((c) => c.content)
        .join('\n'),
    ).toContain(copy.newAgent.rest[0])
    s = run(s, g('tap')).s
    expect(s.interview?.step).toBe('sum')
    expect(create(run(s, g('tap')).fx)[0]).toMatchObject({
      answers: [
        { question: 0, option: 0 },
        { question: 1, option: 0 },
        { question: 2, option: 0 },
      ],
    })
  })

  it('exactly three questions: no «rest» screen', () => {
    let s = withDraft(q(3))
    for (let i = 0; i < 3; i++) s = run(s, g('tap')).s
    expect(s.interview?.step).toBe('sum')
  })

  it('«Хватит, делай» on any question jumps to «Понял так»; earlier answers stay, none for it', () => {
    let s = withDraft(q(4))
    s = run(s, g('tap')).s
    s = run(s, g('swipe_down'), g('swipe_down'), g('swipe_down'), g('tap')).s // 2 варианта + Пропустить + Хватит
    expect(s.interview).toMatchObject({ step: 'sum', answers: [{ question: 0, option: 0 }] })
  })

  it('swipe moves the ▶ inside the list and is clamped; the list is options + «skip» + «enough»', () => {
    const s = withDraft(q(1))
    expect(askRows(s.draft as AgentDraft, 0)).toBe(4)
    const down = run(s, ...Array.from({ length: 9 }, () => g('swipe_down'))).s
    expect(down.interview?.cursor).toBe(3)
    expect(body(down)?.split('\n').at(-1)).toBe(copy.newAgent.pick(true, copy.newAgent.enough))
    expect(run(down, g('swipe_up')).s.interview?.cursor).toBe(2)
    expect(body(s)?.split('\n')[0]).toBe(copy.newAgent.pick(true, 'A0'))
  })

  it('double tap cancels, hold dictates a new draft, nothing is created', () => {
    const s = withDraft(q(2))
    const c = run(s, g('double_tap'))
    expect([c.s.screen, c.s.draft, c.s.interview, create(c.fx)]).toEqual(['idle', null, null, []])
    expect(run(s, g('long_press')).s.screen).toBe('listening')
  })

  it('«Понял так» menu: Adjust dictates (tap ends it), Cancel leaves, Hire creates', () => {
    const s = withDraft([])
    const adjust = run(s, g('swipe_down'), g('tap'))
    expect(adjust.s.listening).toMatchObject({ via: 'menu', purpose: 'command' })
    expect(adjust.fx).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'home' })
    const cancel = run(s, g('swipe_down'), g('swipe_down'), g('tap'))
    expect([cancel.s.screen, create(cancel.fx)]).toEqual(['idle', []])
  })

  it('after hiring the toast has the chosen hero (happy frame); built or unknown avatar → the rookie', () => {
    const toast = (persona: AgentDraft['persona']) => {
      const hired = run(withDraft([], { persona }), g('tap')).s
      return pageFor({ ...hired, screen: 'created' }).images?.[0]?.character
    }
    expect(toast({ avatar: { kind: 'hero', key: 'seller' } })).toEqual({
      name: 'seller',
      frame: 'happy',
      size: 128,
    })
    expect(toast({ avatar: { kind: 'built', key: null } })?.name).toBe('rookie')
    expect(toast({ avatar: { kind: 'hero', key: 'dragon' } })?.name).toBe('rookie')
    expect(toast(undefined)?.name).toBe('rookie')
  })
})

describe("S11': screens", () => {
  it.each(['en', 'ru'] as const)(
    '%s: rookie on the left, ≤ 4 images, one input, inside 576×288',
    (lang) => {
      setLang(lang)
      for (const questions of [q(2), q(5)]) {
        let s = withDraft(questions)
        const pages = [pageFor(s)]
        // до «Понял так» включительно: следующий тап уже нанимает
        while (s.interview?.step !== 'sum') {
          s = run(s, g('tap')).s
          pages.push(pageFor(s))
        }
        for (const [k, p] of pages.entries()) {
          expect(p.images?.length ?? 0).toBeLessThanOrEqual(4)
          // вопросы — «Новенький»; «Понял так» — персонаж, который агент получит после «Нанять» (по icon_key черновика)
          expect(p.images?.[0]?.character?.name).toBe(k === pages.length - 1 ? 'seller' : 'rookie')
          expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
          for (const c of p.containers) expect(c.x + c.w <= 576 && c.y + c.h <= 288).toBe(true)
          for (const c of p.containers) {
            const img = p.images?.[0]
            if (img && c.y < img.y + img.h && c.y + c.h > img.y)
              expect(c.x, c.name).toBeGreaterThanOrEqual(img.x + img.w)
          }
        }
      }
      setLang('en')
    },
  )

  it('F31-4: moving the ▶ and going to the next question never resends the character', async () => {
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
    let s = withDraft(q(3))
    const r = createRenderer(bridge)
    await r.render(s)
    calls.length = 0
    for (const e of [g('swipe_down'), g('swipe_up'), g('tap'), g('swipe_down'), g('tap')]) {
      s = run(s, e).s
      await r.render(s)
    }
    expect(s.interview).toMatchObject({ step: 'ask', q: 2 })
    expect(calls.length).toBeGreaterThan(0)
    expect(calls.filter((c) => c !== 'upgrade')).toEqual([])
  })
})
