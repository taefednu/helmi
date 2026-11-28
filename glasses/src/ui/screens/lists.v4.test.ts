import { afterEach, describe, expect, it } from 'vitest'
import type { AgentTile, Item } from '../../api/types'
import { config } from '../../config'
import { setLang, type Lang } from '../../copy'
import { setBigTextSupport } from '../../lib/bigtext'
import { seedAgents, seedItems } from '../../mocks/seed'
import { initialState, reduce, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { createRenderer, type RenderBridge } from '../render'
import { pageFor } from './index'
import type { PageSpec } from './page'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const seeded = (over: Partial<AppState>): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items: seedItems(NOW),
  agents: seedAgents(NOW),
  ...over,
})
const clones = (agent: string, n: number): Item[] =>
  Array.from({ length: n }, (_, i) => {
    const own = seedItems(NOW).filter((x) => x.agent_id === agent) // разные состояния по кругу
    const src = own[i % own.length] as Item
    return { ...src, id: `${src.id}-${i}`, title: `${src.title} ${i + 1}` }
  })
const tile = (i: number): AgentTile => ({
  id: 'a' + i,
  name: 'Agent ' + i,
  icon_key: 'generic',
  line: 'Всё спокойно',
  needs_you: 0,
})
const queue = (n: number) =>
  Array.from({ length: n }, (_, i) => ({
    id: String(i),
    version: 1,
    status: 'pending' as const,
    created_at: '2026-11-26T10:00:00Z',
    source: 'incoming' as const,
    from: 'Sender ' + i,
    gist: 'Предлагает встретиться в субботу в два часа дня, но у тебя там зал',
    proposal: 'p',
    preview: 'v',
    actions: [],
  }))

const screens: Record<string, AppState> = {
  errands: seeded({ screen: 'agent', agentId: 'errands' }),
  clients: seeded({ screen: 'agent', agentId: 'clients' }),
  pitcher: seeded({ screen: 'agent', agentId: 'pitcher' }),
  digestCompact: seeded({ screen: 'agent', agentId: 'digest' }),
  errandsMany: seeded({ screen: 'agent', agentId: 'errands', items: clones('errands', 9) }),
  more: seeded({ screen: 'more', agents: Array.from({ length: 9 }, (_, i) => tile(i)) }),
  people: seeded({ screen: 'people', agentId: 'inbox', queue: queue(8) }),
}

const hit = (
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

afterEach(() => {
  setBigTextSupport(undefined)
  setLang(config.lang)
})

describe("list screens on the v4 grid: S6', S4, «More»", () => {
  it.each(['en', 'ru', 'xx'] as const)(
    '%s: limits, text on the grid, no picture over a text, nothing scrolls',
    (lang: Lang) => {
      for (const canvas of [true, false]) {
        setBigTextSupport(canvas)
        setLang(lang)
        for (const [name, s] of Object.entries(screens)) {
          const p: PageSpec = fitPage(pageFor(s))
          const imgs = p.images ?? []
          expect(p.containers.length, name).toBeLessThanOrEqual(8)
          expect(imgs.length, name).toBeLessThanOrEqual(4)
          expect(
            p.containers.filter((c) => c.capture),
            name,
          ).toHaveLength(1)
          expect(
            p.containers.filter(overflows).map((c) => c.name),
            name,
          ).toEqual([])
          const ids = [...p.containers.map((c) => c.id), ...imgs.map((i) => i.id)]
          expect(new Set(ids).size, name).toBe(ids.length)
          for (const c of p.containers) {
            expect(c.y + c.h, name + c.name).toBeLessThanOrEqual(288)
            expect(
              imgs.some((i) => hit(c, i)),
              name + ' ' + c.name,
            ).toBe(false)
          }
          // Свой текст (по ключам copy) не режется guard'ом: en и ru помещаются целиком.
          if (lang !== 'xx') {
            const raw = pageFor(s).containers
            for (const c of p.containers)
              expect(c.content, name + ' ' + c.name).toBe(raw.find((r) => r.id === c.id)?.content)
          }
        }
      }
    },
  )

  it.each(['en', 'ru', 'xx'] as const)(
    '%s: no state glyphs ◐ ■ in any list, one ▶ at most per list',
    (lang: Lang) => {
      setLang(lang)
      for (const [name, s] of Object.entries(screens)) {
        const rows = pageFor(s).containers.filter((c) => /^(item|row)/.test(c.name))
        for (const c of rows) expect(c.content, name + ' ' + c.name).not.toMatch(/[◐■]/)
        expect(rows.filter((c) => c.content.includes('▶')).length, name).toBeLessThanOrEqual(1)
      }
    },
  )

  it('the rows start at y=44 on the 27 px step, right of the character at x=160', () => {
    const p = pageFor(screens.errands as AppState)
    const rows = p.containers.filter((c) => c.name.startsWith('item'))
    expect(rows.map((c) => c.y)).toEqual([44, 98, 152])
    for (const c of rows) expect(c.x + (c.padding ?? 0)).toBe(160)
  })

  it.each([
    ['errandsMany', 'item'],
    ['more', 'lines'],
    ['people', 'lines'],
  ])('%s: a swipe changes only text — no rebuild, no pictures resent', async (name) => {
    setBigTextSupport(true)
    let s = screens[name] as AppState
    const calls: string[] = []
    const bridge: RenderBridge = {
      createStartUpPageContainer: () => Promise.resolve(0 as never),
      rebuildPageContainer: () => (calls.push('rebuild'), Promise.resolve(true)),
      textContainerUpgrade: () => (calls.push('upgrade'), Promise.resolve(true)),
      updateImageRawData: () => (calls.push('image'), Promise.resolve(0 as never)),
    }
    const r = createRenderer(bridge)
    await r.render(s)
    calls.length = 0
    const key = (x: AppState) =>
      JSON.stringify(pageFor(x).containers.map((c) => ({ ...c, content: '' })))
    const first = key(s)
    for (let i = 0; i < 7; i++) {
      s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
      expect(key(s)).toBe(first)
      await r.render(s)
    }
    expect(calls).not.toContain('rebuild')
    expect(calls).not.toContain('image')
    expect(calls).toContain('upgrade')
  })
})
