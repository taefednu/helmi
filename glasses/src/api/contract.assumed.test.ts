import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { seedAgentDraft } from '../mocks/seed'
import { DraftAssumed, ServerEvent } from './types'

/** e2e cp-5 27.11: бэкенд прислал assumed «rules», схема очков его не знала и выбросила весь agent.draft. */
describe('agent.draft assumed: the glasses accept every value the backend can send', () => {
  const spec = readFileSync(new URL('../../../backend/nod/agent/spec.py', import.meta.url), 'utf8')
  const block = /^Assumed = Literal\[([^\]]*)\]/m.exec(spec)?.[1] ?? ''
  const backend = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1])

  it('the same set as backend/nod/agent/spec.py Assumed', () => {
    expect(backend.length).toBeGreaterThan(0)
    expect([...DraftAssumed.options].sort()).toEqual([...backend].sort())
  })

  it('a draft with «rules» passes the server-event schema', () => {
    const payload = { ...seedAgentDraft(), assumed: ['scope', 'rules'] }
    expect(ServerEvent.safeParse({ type: 'agent.draft', payload }).success).toBe(true)
  })
})
