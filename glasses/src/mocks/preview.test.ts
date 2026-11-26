import { afterEach, describe, expect, it } from 'vitest'
import { PREVIEW_SCREENS, TIMERS, config } from '../config'
import { copy, getLang, setLang } from '../copy'
import { pageFor } from '../ui/screens'
import { agentItems, currentItem, initialState, reduce, type AppState } from '../state/machine'
import { lenientMic, previewEvents, previewMic, previewStart } from './preview'

const now = new Date('2026-11-26T10:05:00Z')
const run = (screen: (typeof PREVIEW_SCREENS)[number]): AppState =>
  previewEvents(screen, now).reduce(
    (s, e) => reduce(s, e).state,
    initialState(previewStart(screen)),
  )

afterEach(() => setLang(config.lang)) // lang_* меняют язык copy

describe('preview', () => {
  it.each(PREVIEW_SCREENS)('%s reaches its own screen', (screen) => {
    const own: Partial<Record<(typeof PREVIEW_SCREENS)[number], string>> = {
      incoming: 'idle',
      home: 'idle',
      home_more: 'idle',
      agent_card: 'card',
      undoing: 'sending',
      catch_up: 'card',
      errands: 'agent',
      clients: 'agent',
      pitcher: 'agent',
      agent_empty: 'agent',
      inbox_empty: 'agent',
      item_needs_you: 'item',
      item_waiting: 'item',
      item_done: 'item',
      item_failed: 'item',
      item_listening: 'listening',
      agent_thinking: 'thinking',
      agent_slow: 'thinking',
      digest_compact: 'agent',
      pitch_prompter: 'item',
      pitch_prompter_next: 'item',
      new_agent: 'newagent',
      lang_en: 'idle',
      lang_ru: 'idle',
    }
    expect(run(screen).screen).toBe(own[screen] ?? screen)
  })
  it('sending and undoing previews carry the undo window of the card being sent', () => {
    expect(pageFor(run('sending')).containers.find((c) => c.name === 'hint')?.content).toBe(
      copy.sending.countdown(Math.ceil(TIMERS.mockUndoMs / 1000)),
    )
    expect(run('undoing').undoLeftMs).toBe(TIMERS.mockUndoMs)
  })
  it('agent_thinking shows 3 steps for the item, agent_slow adds the slow flag', () => {
    expect(run('agent_thinking')).toMatchObject({ actingItem: expect.any(String), slow: false })
    expect(run('agent_thinking').steps).toHaveLength(3)
    expect(run('agent_slow').slow).toBe(true)
  })
  it.each([
    ['item_needs_you', 'needs_you'],
    ['item_waiting', 'waiting'],
    ['item_done', 'done'],
    ['item_failed', 'failed'],
  ] as const)('%s opens an item in state %s', (screen, state) => {
    expect(currentItem(run(screen))?.state).toBe(state)
  })
  it('agent_empty is S6 without items', () => {
    expect(agentItems(run('agent_empty'))).toEqual([])
  })
  it('incoming is the home screen with the series counter', () => {
    const s = run('incoming')
    expect(s.status.incoming).toBe(1)
    expect(s.status.incoming_from).toBeTruthy()
  })
  it('catch_up: the count on S15 equals the cards the tap opens (not an empty home)', () => {
    let s = run('catch_up')
    const n = Number(/\d+/.exec(s.queue.find((c) => c.source === 'catch_up')?.gist ?? '')?.[0])
    expect(n).toBeGreaterThan(0)
    s = reduce({ ...s, guardMs: 1e6 }, { kind: 'gesture', gesture: 'tap' }).state
    expect(s.screen).toBe('card')
    expect(s.queue.filter((c) => c.source !== 'catch_up' && c.status === 'pending')).toHaveLength(n)
    expect(s.cardId).not.toBeNull()
  })
  it('catch_up is the CARD screen: no recipient line, no actions', () => {
    const s = run('catch_up')
    expect(s.screen).toBe('card')
    const page = pageFor(s)
    const text = page.containers.map((c) => c.content).join('\n')
    expect(text).toContain('While Inbox was paused, 7 messages')
    expect(text).not.toContain('To:')
  })
  it('catch_up is S15: sentence (3), ▶ question (4), two-gesture hint (1)', () => {
    const by = (n: string) => pageFor(run('catch_up')).containers.find((c) => c.name === n)
    expect(by('msg')).toMatchObject({
      content: expect.stringContaining('7 messages'),
      brightness: 3,
    })
    expect(by('reply')).toMatchObject({ content: copy.card.catchUp.act, brightness: 4 })
    expect(by('hint')).toMatchObject({ content: copy.card.catchUp.hint, brightness: 1 })
    expect(by('who')?.content ?? '').toBe('')
    expect(copy.card.catchUp.act.startsWith('▶')).toBe(true)
  })
  it('undoing is SENDING with the undo already sent', () => {
    expect(run('undoing').undoing).toBe(true)
  })
  it('listening shows a level, thinking shows 3 steps, failed has a reason', () => {
    expect(run('listening').level).toBeGreaterThan(0)
    expect(run('thinking').steps).toHaveLength(3)
    expect(run('failed').failureText).not.toBe('')
    expect(run('done').doneSummary.length).toBeGreaterThan(0)
  })
  it('F21-1: lang_en / lang_ru switch the language through the status event', () => {
    run('lang_en')
    expect(getLang()).toBe('en')
    run('lang_ru')
    expect(getLang()).toBe('ru')
  })

  it('pairing shows a 6-digit code and the url, both inside copy budgets untruncated', () => {
    const { code, url } = run('pairing').pairing
    expect(code).toMatch(/^\d{6}$/)
    expect(copy.pairing.code(code ?? '')).toBe(`Code: ${code}`)
    expect(copy.pairing.open(url ?? '')).toBe(`Open ${url} on your laptop`)
  })
  it('previewMic starts without a bridge and reports success', async () => {
    await expect(previewMic.start()).resolves.toBe(true)
    await expect(previewMic.stop()).resolves.toBeUndefined()
  })
  it('lenientMic reports success even when the real mic refuses', async () => {
    const real = { start: () => Promise.resolve(false), stop: () => Promise.resolve() }
    await expect(lenientMic(real).start()).resolves.toBe(true)
  })
})
