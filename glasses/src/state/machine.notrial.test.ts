import { describe, expect, it } from 'vitest'
import type { ServerEvent } from '../api/types'
import { copy, dictionaries } from '../copy'
import { seedAgentDraft } from '../mocks/seed'
import { pageFor } from '../ui/screens'
import type { AppEvent } from './events'
import { initialState, reduce, type AppState } from './machine'

/** F30-4: без пробного прогона нанять нельзя — S11' показывает причину вместо прогона и без «Нанять». */
const g = (gesture: 'tap' | 'swipe_down'): AppEvent => ({ kind: 'gesture', gesture })
const srv = (event: ServerEvent): AppEvent => ({ kind: 'server', event })
function run(s: AppState, ...events: AppEvent[]) {
  const fx: { kind: string }[] = []
  for (const e of events) {
    const r = reduce(s, e)
    s = r.state
    fx.push(...r.effects)
  }
  return { s, fx }
}
const thinking: AppState = {
  ...initialState(),
  screen: 'thinking',
  ctx: { context: 'home', returnTo: 'idle' },
}
const atDraft = (d: ReturnType<typeof seedAgentDraft>) =>
  run(thinking, srv({ type: 'agent.draft', payload: d })).s
const text = (s: AppState) =>
  pageFor(s)
    .containers.map((c) => c.content)
    .join('\n')
const create = (fx: { kind: string }[]) => fx.filter((f) => f.kind === 'agent_create')

describe.each(['ru', 'en'] as const)('S11 without a trial run (%s)', (lang) => {
  const t = dictionaries[lang]
  it.each(['telegram_off', 'model', 'empty'] as const)('%s: reason line, no «Hire»', (why) => {
    const s = atDraft(seedAgentDraft(why))
    // pageFor читает активный язык через copy; проверяем и словарь, и экран на активном языке
    expect(text(s)).toContain(copy.newAgent.noTrial[why])
    expect(t.newAgent.noTrial[why]).not.toBe('')
    const sel = pageFor(s).containers.find((c) => c.name === 'sel')?.content
    expect(sel).toBe(copy.card.pick(copy.newAgent.hireNoTrial[0] ?? ''))
    expect(text(s)).not.toContain(copy.newAgent.hire[0] ?? '?')
  })
})

describe('S11 without a trial run: gestures', () => {
  it('no tap sends agent.create: first item adjusts (mic), second cancels', () => {
    const s = atDraft(seedAgentDraft('model'))
    const adjust = run(s, g('tap'))
    expect(create(adjust.fx)).toEqual([])
    expect(adjust.fx).toContainEqual(expect.objectContaining({ kind: 'mic', on: true }))
    const cancel = run(s, g('swipe_down'), g('tap'))
    expect(create(cancel.fx)).toEqual([])
    expect(cancel.s).toMatchObject({ screen: 'idle', draft: null })
    // курсор не уходит за два пункта
    expect(run(s, g('swipe_down'), g('swipe_down')).s.interview?.cursor).toBe(1)
  })

  it('server trial_required after hire returns to S11 with the reason and no «Hire»', () => {
    const ok = atDraft(seedAgentDraft())
    const hired = run(ok, g('tap'))
    expect(create(hired.fx)).toHaveLength(1)
    const s = run(
      hired.s,
      srv({ type: 'error', payload: { code: 'trial_required', message: 'trial required' } }),
    ).s
    expect(s).toMatchObject({ screen: 'newagent', ctx: null, hired: null })
    expect(s.draft?.trial_error).toBe('model')
    expect(s.draft?.trial).toBeUndefined()
    expect(text(s)).toContain(copy.newAgent.noTrial.model)
    expect(create(run(s, g('tap')).fx)).toEqual([])
  })
})
