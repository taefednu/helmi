import { describe, expect, it } from 'vitest'
import type { Card, ServerEvent } from '../api/types'
import { TIMERS } from '../config'
import { seedAgentDraft, seedAgents, seedEditToast, seedItems } from '../mocks/seed'
import type { AppEvent } from './events'
import { copy } from '../copy'
import { initialState, reduce, type AppState } from './machine'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const run = (events: AppEvent[], from: AppState = initialState('idle')) => {
  let s = from
  const fx: unknown[] = []
  for (const e of events) {
    const r = reduce(s, e)
    s = r.state
    fx.push(...r.effects)
  }
  return { s, fx }
}
const g = (gesture: 'tap' | 'double_tap' | 'long_press' | 'long_release'): AppEvent => ({
  kind: 'gesture',
  gesture,
})
const srv = (event: ServerEvent): AppEvent => ({ kind: 'server', event })
const hello: AppEvent = srv({
  type: 'hello',
  payload: {
    status: {
      agent: 'live',
      mode: 'mock',
      waiting: 0,
      done_today: 0,
      incoming: 0,
      integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
    },
    queue: [],
    recent: [],
    now: NOW.toISOString(),
    agents: seedAgents(NOW),
    items: seedItems(NOW),
  },
})
const draft = seedAgentDraft()
const draftEv = srv({ type: 'agent.draft', payload: draft })
const tick = (ms: number): AppEvent => ({ kind: 'tick', elapsedMs: ms })

/** Удержание на главном → речь отпущена → пришёл черновик. */
const atDraft = () => run([hello, g('long_press'), g('long_release'), draftEv])

describe('voice on the main screen creates an agent (F11)', () => {
  it('hold on S1 listens with context home', () => {
    const { s, fx } = run([hello, g('long_press')])
    expect(s.screen).toBe('listening')
    expect(fx).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'home' })
  })

  it('draft after release opens S11 with the draft id', () => {
    const { s } = atDraft()
    expect(s.screen).toBe('newagent')
    expect(s.draft).toMatchObject({ id: draft.draft_id, spec: { name: draft.spec.name } })
  })

  it('tap creates by draft id, shows the toast, the tile comes from the agents update', () => {
    const a = atDraft()
    const b = run([g('tap')], a.s)
    expect(b.fx).toEqual([{ kind: 'agent_create', draftId: draft.draft_id }])
    expect(b.s.screen).toBe('thinking') // «создан» — только по agent.created
    const tile = {
      id: 'voice-6',
      name: 'Акты',
      icon_key: 'generic' as const,
      line: '',
      needs_you: 0,
    }
    const c = run(
      [
        srv({ type: 'agent.created', payload: { agent_id: 'voice-6' } }),
        srv({ type: 'agents', payload: { agents: [...seedAgents(NOW), tile] } }),
      ],
      b.s,
    )
    expect(c.s.screen).toBe('created')
    expect(c.s.hired).toEqual({ name: draft.spec.name, hero: null })
    expect(c.s.ctx).toBeNull()
    expect(c.s.agents.map((x) => x.name)).toContain('Акты')
    expect(run([tick(TIMERS.createdMs)], c.s).s.screen).toBe('idle')
  })

  it('tap then error unknown_draft shows the failed screen, never «created»', () => {
    const s = run(
      [
        g('tap'),
        srv({ type: 'error', payload: { code: 'unknown_draft', message: 'unknown draft' } }),
      ],
      atDraft().s,
    ).s
    expect(s).toMatchObject({ screen: 'failed', failureText: copy.failed.draftGone, ctx: null })
    expect(run([tick(TIMERS.failedMs)], s).s.screen).toBe('idle')
  })

  it('tap then a silent server ends in timeout, not «created»', () => {
    const slow = run([g('tap'), tick(TIMERS.thinkingTimeoutMs)], atDraft().s).s
    expect(slow).toMatchObject({ screen: 'failed', failureText: copy.failed.timeout })
  })

  it('agent.created without our create tap does not pop the toast', () => {
    const s = run([hello, srv({ type: 'agent.created', payload: { agent_id: 'x' } })]).s
    expect(s.screen).toBe('idle')
  })

  it('double tap on S11 creates nothing and drops the draft', () => {
    const { s, fx } = run([g('double_tap')], atDraft().s)
    expect(s).toMatchObject({ screen: 'idle', draft: null })
    expect(fx).not.toContainEqual(expect.objectContaining({ kind: 'agent_create' }))
  })

  it('hold on S11 dictates again; the new draft replaces the old one', () => {
    const a = run([g('long_press')], atDraft().s)
    expect(a.fx).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'home' })
    expect(run([g('double_tap')], a.s).s).toMatchObject({ screen: 'newagent' }) // отмена: черновик цел
    const b = run(
      [g('long_release'), srv({ type: 'agent.draft', payload: { ...draft, draft_id: 'd2' } })],
      a.s,
    )
    expect(b.s).toMatchObject({ screen: 'newagent', draft: { id: 'd2' } })
  })

  it('a late draft after the user left thinking is ignored', () => {
    const s = run([hello, g('long_press'), g('long_release'), g('double_tap'), draftEv]).s
    expect(s.screen).toBe('idle')
  })

  describe('home hold routed by meaning: errand or plain command instead of a draft', () => {
    const held = [hello, g('long_press'), g('long_release')]
    const errand: Card = {
      id: 'e1',
      version: 1,
      status: 'pending',
      created_at: NOW.toISOString(),
      source: 'command',
      from: 'Alina',
      gist: 'g',
      proposal: 'p',
      preview: 'v',
      actions: [],
    }
    it('an errand proposal card ends on S2 and forgets the home context', () => {
      const s = run([...held, srv({ type: 'card.new', payload: errand })]).s
      expect(s).toMatchObject({ screen: 'card', cardId: 'e1', ctx: null })
      expect(run([draftEv], s).s.screen).toBe('card') // опоздавший черновик не отнимает экран
    })
    it('card.thinking then the ready card ends on S2', () => {
      const s = run([
        ...held,
        srv({ type: 'card.thinking', payload: { card_id: 'e1', from: 'Alina' } }),
        srv({ type: 'card.new', payload: errand }),
      ]).s
      expect(s).toMatchObject({ screen: 'card', cardId: 'e1' })
    })
    it('a command result (card.done of the awaited card) ends on S1', () => {
      const s = run([
        ...held,
        srv({ type: 'card.thinking', payload: { card_id: 'e1', from: 'Alina' } }),
        srv({ type: 'card.done', payload: { card_id: 'e1', summary: ['ok'] } }),
        tick(TIMERS.doneMs),
      ]).s
      expect(s.screen).toBe('idle')
    })
    it('a draft still opens S11 when the backend decides it is a new agent', () => {
      expect(run([...held, draftEv]).s.screen).toBe('newagent')
    })
  })

  it('ai_off error shows the reason instead of hanging in thinking', () => {
    const s = run([
      hello,
      g('long_press'),
      g('long_release'),
      srv({ type: 'error', payload: { code: 'bad_request', message: 'ai_off' } }),
    ]).s
    expect(s.screen).toBe('failed')
    expect(s.ctx).toBeNull()
  })

  it('no_speech (silence) says it did not catch the words', () => {
    const s = run([
      hello,
      g('long_press'),
      g('long_release'),
      srv({ type: 'error', payload: { code: 'bad_request', message: 'no_speech' } }),
    ]).s
    expect(s.screen).toBe('failed')
    expect(s.failureText).toBe(copy.failed.noSpeech)
  })
})

describe('voice inside an agent edits it (F12)', () => {
  const inClients: AppEvent[] = [hello, { kind: 'open_agent', agentId: 'clients' }]
  const edited = srv({
    type: 'agent.edited',
    payload: { agent_id: 'clients', history_id: 'h1', toast: seedEditToast() },
  })

  it('hold on S6 carries the agent id as context', () => {
    const { s, fx } = run([...inClients, g('long_press')])
    expect(s.listening).toMatchObject({ purpose: 'command', context: 'clients', returnTo: 'agent' })
    expect(fx).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'clients' })
  })

  it('hold on S7 of a non-errands agent edits the agent too', () => {
    const { fx } = run([...inClients, g('tap'), g('long_press')])
    expect(fx).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'clients' })
  })

  it('agent.edited shows S12 with the agent name and the phrase, then returns after 2.5 s', () => {
    const a = run([...inClients, g('long_press'), g('long_release'), edited])
    expect(a.s.screen).toBe('remembered')
    expect(a.s.remembered).toEqual({
      name: seedAgents(NOW).find((x) => x.id === 'clients')?.name,
      text: seedEditToast(),
    })
    expect(run([tick(TIMERS.rememberedMs - 1)], a.s).s.screen).toBe('remembered')
    expect(run([tick(TIMERS.rememberedMs)], a.s).s.screen).toBe('agent')
  })

  it('the rebuilt card from the server update stays in the queue during the toast', () => {
    const card = {
      id: 'c1',
      agent_id: 'clients',
      version: 2,
      status: 'pending' as const,
      created_at: NOW.toISOString(),
      source: 'incoming' as const,
      from: 'Rustam',
      gist: 'g',
      proposal: 'Reply',
      preview: 'new text',
      actions: [],
    }
    const a = run([
      ...inClients,
      srv({ type: 'card.new', payload: { ...card, version: 1, preview: 'old' } }),
      g('long_press'),
      g('long_release'),
      srv({ type: 'card.update', payload: card }),
      edited,
    ])
    expect(a.s.screen).toBe('remembered')
    expect(a.s.queue.find((c) => c.id === 'c1')?.preview).toBe('new text')
  })

  it('a late agent.edited (after the wait timed out) still shows the toast on S1, S6 and S7', () => {
    const late = [g('long_press'), g('long_release'), tick(TIMERS.thinkingTimeoutMs)]
    const a = run([...inClients, ...late, tick(TIMERS.failedMs), edited])
    expect(a.s).toMatchObject({ screen: 'remembered', resume: null }) // таймаут увёл на S1
    expect(a.s.remembered?.text).toBe(seedEditToast())
    expect(run([tick(TIMERS.rememberedMs)], a.s).s.screen).toBe('idle')
    const b = run([...inClients, g('tap'), edited])
    expect(b.s).toMatchObject({ screen: 'remembered', resume: 'item' })
    expect(run([hello, edited]).s).toMatchObject({ screen: 'remembered', resume: null })
  })

  it('agent.edited does not interrupt a card or a failure screen', () => {
    const s = run(
      [...inClients, g('long_press'), g('long_release'), g('double_tap')],
      initialState(),
    )
    expect(s.s.screen).not.toBe('remembered')
    expect(run([edited], { ...initialState(), screen: 'failed' }).s.screen).toBe('failed')
  })
})

describe('tap on tile k opens that agent (S1 rows incl. «+ Новый агент»)', () => {
  const tile = (id: string) => ({
    id,
    name: id,
    icon_key: 'generic' as const,
    line: 'l',
    needs_you: 0,
  })
  const helloOf = (ids: string[]) =>
    srv({
      type: 'hello',
      payload: {
        status: {
          agent: 'live',
          mode: 'mock',
          waiting: 0,
          done_today: 0,
          incoming: 0,
          integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
        },
        queue: [],
        recent: [],
        now: NOW.toISOString(),
        agents: ids.map(tile),
        items: [],
      },
    })
  const open = (ids: string[], downs: number) => {
    const h = helloOf(ids)
    const down: AppEvent = { kind: 'gesture', gesture: 'swipe_down' }
    return run([h, ...Array<AppEvent>(downs).fill(down), g('tap')])
  }
  it.each([1, 2, 3, 4])('%i agents: each tile opens its agent', (n) => {
    const ids = ['inbox', 'errands', 'clients', 'pitcher'].slice(0, n)
    ids.forEach((id, i) => {
      const { s } = open(ids, i)
      if (n === 4 && i >= 2) expect(s.screen).toBe(i === 2 ? 'more' : 'listening')
      else expect(s).toMatchObject({ screen: 'agent', agentId: id })
    })
  })
  it('create by voice, then tile 3 -> S6 -> hold edits the new agent (e2e cp-5)', () => {
    const tiles = ['inbox', 'errands', 'clients'].map(tile)
    const down: AppEvent = { kind: 'gesture', gesture: 'swipe_down' }
    const a = run([
      helloOf(['inbox', 'errands']),
      down, // курсор на Поручениях, как после walk_cp3
      g('long_press'),
      g('long_release'),
      draftEv,
      g('tap'),
      srv({ type: 'agent.created', payload: { agent_id: 'clients' } }),
      srv({ type: 'agents', payload: { agents: tiles } }),
      tick(TIMERS.createdMs),
      down,
      down,
      g('tap'),
    ])
    expect(a.s).toMatchObject({ screen: 'agent', agentId: 'clients' })
    const b = run([g('long_press')], a.s)
    expect(b.s.screen).toBe('listening')
    expect(b.fx).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'clients' })
  })
})
