import type { Card } from '../api/types'
import { describe, expect, it } from 'vitest'
import { seed, seedAgentDraft } from '../mocks/seed'
import type { AppEvent } from './events'
import { initialState, reduce, type AppState } from './machine'

/** `agent.draft` с `origin: 'import'`: агент импортирован по ссылке с телефона, диктовки на очках не было. */
const imported: AppEvent = {
  kind: 'server',
  event: { type: 'agent.draft', payload: { ...seedAgentDraft(), origin: 'import' } },
}
const plain: AppEvent = {
  kind: 'server',
  event: { type: 'agent.draft', payload: seedAgentDraft() },
}
const tap: AppEvent = { kind: 'gesture', gesture: 'tap' }
const tick: AppEvent = { kind: 'tick', elapsedMs: 0 }
/** Живой экран: у карточки есть очередь, у отправки — карточка в статусе approved (иначе settle вернёт назад). */
const on = (screen: AppState['screen']): AppState => {
  const card = seed().queue[0] as Card
  const status = screen === 'sending' ? ('approved' as const) : card.status
  return { ...initialState(), queue: [{ ...card, status }], cardId: card.id, screen }
}

describe("import draft opens S11'", () => {
  it.each(['idle', 'agent', 'item', 'more', 'people'] as const)(
    'from %s it opens at once',
    (screen) => {
      const s = reduce(on(screen), imported).state
      expect(s).toMatchObject({
        screen: 'newagent',
        pendingDraft: null,
        draft: { id: 'seed-draft' },
      })
      expect(s.interview).not.toBeNull()
    },
  )

  it.each(['card', 'listening', 'sending', 'thinking'] as const)(
    'on %s it does not interrupt: it waits and opens once the glasses are back on the main screen',
    (screen) => {
      const busy = reduce(on(screen), imported).state
      expect(busy.screen).toBe(screen)
      expect(busy.draft).toBeNull()
      expect(busy.pendingDraft?.id).toBe('seed-draft')
      const back = reduce({ ...busy, screen: 'idle' }, tick).state
      expect(back).toMatchObject({
        screen: 'newagent',
        pendingDraft: null,
        draft: { id: 'seed-draft' },
      })
    },
  )

  it('after it opens everything is as usual: tap hires with the draft id', () => {
    const open = reduce(on('idle'), imported).state
    const sum = {
      ...open,
      interview: open.interview && { ...open.interview, step: 'sum' as const },
    }
    expect(reduce(sum, tap).effects).toContainEqual({ kind: 'agent_create', draftId: 'seed-draft' })
  })

  it('an ordinary draft is still ignored on the main screen: only an answer to our own dictation opens', () => {
    expect(reduce(on('idle'), plain).state.screen).toBe('idle')
  })
})
