import { caps } from './page'
import { ImageRawDataUpdateResult } from '@evenrealities/even_hub_sdk'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type { AgentTile } from '../../api/types'
import { copy, dictionaries, getLang, setLang } from '../../copy'
import { seedAgents } from '../../mocks/seed'
import { initialState, reduce, type AppState } from '../../state/machine'
import { createRenderer, type RenderBridge } from '../render'
import { pageFor } from './index'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const tiles = seedAgents(NOW) // 5 агентов: inbox, errands, clients, pitcher, digest
const tile = (id: string, needs_you = 0): AgentTile => ({
  id,
  name: id,
  icon_key: 'generic',
  line: 'Всё спокойно',
  needs_you,
})
const home = (agents: AgentTile[], over: Partial<AppState> = {}): AppState => ({
  ...initialState('idle'),
  agents,
  ...over,
})
const by = (s: AppState) => Object.fromEntries(pageFor(s).containers.map((c) => [c.name, c]))

describe('S1 tiles', () => {
  it.each([1, 2, 3, 4, 5, 8])(
    'F5-1 / F31-3: %i agents → ≤ 3 characters (≤ 4 images), ≤ 8 text containers, one input',
    (n) => {
      const p = pageFor(home(Array.from({ length: n }, (_, i) => tile('a' + i))))
      expect((p.images ?? []).length).toBeLessThanOrEqual(3)
      expect(p.containers.length).toBeLessThanOrEqual(8)
      expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
      for (const i of p.images ?? [])
        expect([i.w, i.h, i.character === undefined]).toEqual([96, 96, false])
    },
  )

  it("S1': header, time, a column per tile: name and the status phrase under the character", () => {
    const c = by(home(tiles.slice(0, 3), { nowMs: new Date(2026, 10, 26, 14, 32).getTime() }))
    expect(c.hdr?.content).toBe(caps(copy.idle.header(false, 12))) // needs_you: 9 + 1 + 2 + 0
    expect(c.time?.content).toBe('14:32')
    expect(c.t1?.content).toBe(`▶ Inbox\n${copy.idle.status('Amal is waiting for a reply')}`)
    expect(c.t2?.content.startsWith('   ')).toBe(true) // курсор только у выбранной
    expect(c.t2?.content).toContain('Alina replied')
  })

  it('F5-1: all calm → «Helmi · всё спокойно»-style header, tidy tone', () => {
    const c = by(home([tile('a'), tile('b')]))
    expect(c.hdr?.content).toBe(caps(copy.idle.header(false, 0)))
  })

  it('F5-2: needs_you tile is bright, the others dim; no tile has a frame (▶ alone marks the selection)', () => {
    const p = pageFor(home([tile('a', 2), tile('b', 0)]))
    const [t1, t2] = p.containers.filter((c) => /^t\d$/.test(c.name))
    expect([t1?.brightness, t1?.borderWidth]).toEqual([4, undefined])
    expect([t2?.brightness, t2?.borderWidth]).toEqual([2, undefined])
    expect((p.images ?? []).map((i) => i.tone)).toEqual(['bright', 'dim'])
  })

  it('the ▶ marker sits on the tile that a tap opens, whichever tile needs you', () => {
    const four = [tile('a', 0), tile('b', 2), tile('c', 0)]
    let s = home(four)
    for (const want of ['a', 'b', 'c']) {
      const marked = Object.values(by(s)).filter((c) => c.content.startsWith('▶'))
      expect(marked.map((c) => c.name)).toEqual([`t${'abc'.indexOf(want) + 1}`])
      expect(Object.values(by(s)).some((c) => c.borderWidth)).toBe(false)
      expect(reduce(s, { kind: 'gesture', gesture: 'tap' }).state).toMatchObject({ agentId: want })
      s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    }
  })

  it('F5-3: more than 3 agents → 2 columns, «Ещё N» as the 3rd, then «+ Новый агент»; 2 images', () => {
    const p = pageFor(home(tiles))
    const rows = p.containers.filter((c) => /^t\d$/.test(c.name))
    expect(rows[0]?.content).toContain('Inbox')
    expect(rows[1]?.content).toContain('Errands')
    expect(rows[2]?.content).toBe(copy.idle.more(false, 3))
    expect(rows[3]?.content).toBe(`${copy.idle.newAgent(false)}\n${copy.idle.newAgentLabel}`)
    expect((p.images ?? []).length).toBe(2)
  })

  it("S1': «+ Новый агент» is a text container in the last column, never an image", () => {
    for (const n of [1, 3, 5]) {
      const p = pageFor(home(tiles.slice(0, n)))
      const cols = p.containers.filter((c) => /^t\d$/.test(c.name))
      const last = cols[cols.length - 1]
      expect(last?.content).toBe(`${copy.idle.newAgent(false)}\n${copy.idle.newAgentLabel}`)
      expect(last?.capture).toBe(false)
      expect((p.images ?? []).every((i) => i.x + i.w <= (last?.x ?? 0))).toBe(true) // над ней картинки нет
    }
  })

  it("S1': characters — base agents by id, bright only where needs_you", () => {
    const p = pageFor(home([tile('inbox', 3), tile('errands', 0), tile('x', 0)]))
    expect((p.images ?? []).map((i) => [i.character?.name, i.tone])).toEqual([
      ['postman', 'bright'],
      ['negotiator', 'dim'],
      ['rookie', 'dim'],
    ])
  })

  it("S1': tile.character (the chosen persona) wins over the agent type", () => {
    const p = pageFor(
      home([
        { ...tile('x', 0), character: 'owl' },
        { ...tile('inbox', 0), character: 'scout' },
      ]),
    )
    expect((p.images ?? []).map((i) => i.character?.name)).toEqual(['owl', 'scout'])
  })

  it("S1': «hidden N» only on Inbox and only when N > 0; ru wording", () => {
    const withHidden = (n: number | undefined) =>
      by(
        home([tile('inbox', 1), tile('a', 1)], {
          status: { ...initialState().status, hidden_today: n },
        }),
      )
    expect(withHidden(37).t1?.content.split('\n')).toContain(copy.idle.hidden(37))
    expect(withHidden(37).t2?.content).not.toContain(copy.idle.hidden(37))
    expect(withHidden(0).t1?.content).not.toContain(copy.idle.hidden(0))
    expect(withHidden(undefined).t1?.content.split('\n')).toHaveLength(2)
    expect(dictionaries.en.idle.hidden(37)).toBe('37 hidden')
    expect(dictionaries.ru.idle.hidden(37)).toBe('37 скрыто')
  })

  it("S1': tap on «+ Новый агент» starts voice for a new agent with the «Say which agent» prompt", () => {
    let s = home([tile('a')])
    s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state // t2 = «+ Новый агент»
    expect(by(s).t2?.content).toBe(`${copy.idle.newAgent(true)}\n${copy.idle.newAgentLabel}`)
    const r = reduce(s, { kind: 'gesture', gesture: 'tap' })
    expect(r.state).toMatchObject({ screen: 'listening', listening: { context: 'home' } })
    expect(r.effects).toContainEqual({ kind: 'mic', on: true, purpose: 'command', context: 'home' })
    expect(pageFor(r.state).containers[0]?.content).toContain(copy.listening.newAgent)
  })

  it('F5-3: swipe to «Ещё N», tap opens the list of the rest, tap there opens that agent', () => {
    let s = home(tiles)
    for (let i = 0; i < 2; i++) s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    expect(by(s).t3?.content).toBe(copy.idle.more(true, 3))
    s = reduce(s, { kind: 'gesture', gesture: 'tap' }).state
    expect(s.screen).toBe('more')
    const list = by(s).list?.content.split('\n')
    expect(list).toHaveLength(3)
    expect(list?.[0]).toContain('Clients')
    expect(list?.[2]).toContain('Digest')
    s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
    s = reduce(s, { kind: 'gesture', gesture: 'tap' }).state
    expect(s).toMatchObject({ screen: 'agent', agentId: 'digest' })
  })
})

function fake() {
  const calls: string[] = []
  const bridge: RenderBridge = {
    createStartUpPageContainer: () => {
      calls.push('create')
      return Promise.resolve(0 as never)
    },
    rebuildPageContainer: () => {
      calls.push('rebuild')
      return Promise.resolve(true)
    },
    textContainerUpgrade: () => {
      calls.push('upgrade')
      return Promise.resolve(true)
    },
    updateImageRawData: () => {
      calls.push('image')
      return Promise.resolve(ImageRawDataUpdateResult.success)
    },
  }
  return { bridge, calls }
}

describe('S1 redraw', () => {
  it('F5-5: status text and swipe change text only — 0 image updates, 0 rebuilds', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    let s = home(tiles.slice(0, 3))
    await r.render(s)
    expect(f.calls.filter((c) => c === 'image')).toHaveLength(3) // персонажи уходят один раз, при создании
    f.calls.length = 0
    // агент прислал новую фразу статуса (needs_you прежний)
    s = reduce(s, {
      kind: 'server',
      event: {
        type: 'agents',
        payload: { agents: tiles.slice(0, 3).map((t) => ({ ...t, line: 'Новая фраза ' + t.id })) },
      },
    }).state
    await r.render(s)
    for (let i = 0; i < 3; i++) {
      // курсор проходит тусклую колонку и «+ Новый агент»: ничего, кроме текста, не меняется
      s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
      await r.render(s)
    }
    expect(f.calls.filter((c) => c === 'image')).toHaveLength(0)
    expect(f.calls.filter((c) => c === 'rebuild')).toHaveLength(0)
    expect(f.calls).toContain('upgrade')
  })

  it('F5-5: needs_you flipping to 0 repaints the tile (rebuild + new icons) — the only case', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    const three = tiles.slice(0, 3)
    await r.render(home(three))
    f.calls.length = 0
    await r.render(home(three.map((t) => ({ ...t, needs_you: 0 }))))
    expect(f.calls[0]).toBe('rebuild')
    expect(f.calls.filter((c) => c === 'image')).toHaveLength(3)
  })
})

describe("S1' hidden count in the pseudo-locale xx", () => {
  const before = getLang()
  beforeAll(() => setLang('xx'))
  afterAll(() => setLang(before))
  it('the number sits in the first wrapped line of the hidden row (never cut off)', () => {
    const t1 = by(
      home(tiles.slice(0, 3), { status: { ...initialState().status, hidden_today: 37 } }),
    ).t1
    // Строка «скрыто» последняя и не съедена переносом статуса: число видно, даже если хвост урезан «…».
    expect((t1?.content ?? '').split('\n').at(-1)).toContain('37')
  })
})
