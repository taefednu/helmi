import { caps } from './ui/screens/page'
import { afterEach, describe, expect, it } from 'vitest'
import { config } from './config'
import { copy, getLang, setLang } from './copy'
import { initialState, reduce, type AppState } from './state/machine'
import { pageFor } from './ui/screens'
import { seed } from './mocks/seed'

const NOW = new Date('2026-11-26T10:05:00Z')
const CYRILLIC = /[А-Яа-яЁё]/

afterEach(() => setLang(config.lang))

const texts = (s: AppState): string =>
  pageFor(s)
    .containers.map((c) => c.content ?? '')
    .join('\n')

/** Экраны без серверных данных: весь их текст — из copy.ts. */
const SCREENS = [
  'idle',
  'listening',
  'thinking',
  'failed',
  'offline',
  'pairing',
  'receipt',
] as const
const state = (screen: (typeof SCREENS)[number]): AppState => ({
  ...initialState(screen === 'pairing' ? 'pairing' : 'idle'),
  screen,
  agentId: screen === 'receipt' ? 'inbox' : null,
  nowMs: NOW.getTime(),
})
const status = (lang: 'en' | 'ru') =>
  ({
    kind: 'server',
    event: { type: 'status', payload: { ...seed(NOW).status, lang } },
  }) as const

// tz: F21-1
describe('F21-1: language switches at runtime', () => {
  it('status.lang changes copy and every screen text, back and forth', () => {
    setLang('ru')
    const before = Object.fromEntries(SCREENS.map((sc) => [sc, texts(state(sc))]))
    for (const sc of SCREENS) expect(before[sc], sc).toMatch(CYRILLIC)

    const en = reduce(state('idle'), status('en')).state
    expect(getLang()).toBe('en')
    expect(en.status?.lang).toBe('en')
    for (const sc of SCREENS) {
      const after = texts(state(sc))
      expect(after, sc).not.toMatch(CYRILLIC)
      expect(after, sc).not.toBe(before[sc])
    }
    expect(copy.idle.header(false, 0)).not.toMatch(CYRILLIC)

    reduce(en, status('ru'))
    expect(getLang()).toBe('ru')
    expect(texts(state('idle'))).toBe(before.idle)
  })

  it('receipt header takes the agent name from the current language', () => {
    setLang('ru')
    expect(texts(state('receipt'))).toContain(caps(copy.agent.names.inbox))
    setLang('en')
    expect(texts(state('receipt'))).toContain(caps(copy.agent.names.inbox))
  })

  it('a restored snapshot sets the language before hello', () => {
    setLang('en')
    reduce(state('idle'), {
      kind: 'restored',
      snapshot: { queue: [], status: { ...seed(NOW).status, lang: 'ru' } },
    })
    expect(getLang()).toBe('ru')
  })

  it('a language change is persisted; an unchanged one is not', () => {
    const ru = reduce(state('idle'), status('ru'))
    expect(ru.effects).toContainEqual({ kind: 'persist' })
    const again = reduce(ru.state, status('ru'))
    expect(again.effects).not.toContainEqual({ kind: 'persist' })
  })

  it('hello carries the language too', () => {
    setLang('ru')
    const s = seed(NOW)
    reduce(state('idle'), {
      kind: 'server',
      event: {
        type: 'hello',
        payload: {
          status: { ...s.status, lang: 'en' },
          queue: [],
          recent: [],
          now: NOW.toISOString(),
        },
      },
    })
    expect(getLang()).toBe('en')
  })

  it('a status without lang (mock, old snapshot) keeps the current language', () => {
    setLang('ru')
    reduce(state('idle'), { kind: 'server', event: { type: 'status', payload: seed(NOW).status } })
    expect(getLang()).toBe('ru')
  })
})
