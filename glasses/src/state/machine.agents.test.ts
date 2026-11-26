import { describe, expect, it } from 'vitest'
import type { ServerEvent } from '../api/types'
import { TIMERS } from '../config'
import { seedAgentDraft, seedAgents, seedEditToast, seedItems } from '../mocks/seed'
import type { AppEvent } from './events'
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
    expect(b.s.screen).toBe('created')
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
    expect(c.s.agents.map((x) => x.name)).toContain('Акты')
    expect(run([tick(TIMERS.createdMs)], c.s).s.screen).toBe('idle')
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

  it('agent.edited without our dictation does not pop a toast', () => {
    expect(run([...inClients, edited]).s.screen).toBe('agent')
  })
})
