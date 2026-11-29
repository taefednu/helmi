import { afterEach, describe, expect, it } from 'vitest'
import type { AgentTile } from '../../api/types'
import { copy, setLang } from '../../copy'
import { setBigTextSupport } from '../../lib/bigtext'
import { ROW, shapesOf } from '../../lib/rowframe'
import { initialState, reduce, type AppState } from '../../state/machine'
import { fitPage, overflows } from '../fit'
import { createRenderer, type RenderBridge } from '../render'
import { pageFor } from './index'

const tile = (id: string, needs_you = 0): AgentTile => ({
  id,
  name: id,
  icon_key: 'generic',
  line: 'Всё спокойно',
  needs_you,
})
const home = (n: number, over: Partial<AppState> = {}): AppState => ({
  ...initialState('idle'),
  agents: Array.from({ length: n }, (_, i) => tile('a' + i, i === 0 ? 2 : 0)),
  ...over,
})

afterEach(() => {
  setBigTextSupport(undefined)
  setLang('en')
})

describe("S1' row frame (canvas present)", () => {
  it.each(['en', 'ru', 'xx'] as const)(
    '%s: 1..8 agents → row tiles ≤ 288×144 + «waiting» glyph ≤ 4 images, none over text, no text scrolls',
    (lang) => {
      setBigTextSupport(true)
      setLang(lang)
      for (let n = 1; n <= 8; n++) {
        const p = fitPage(pageFor(home(n)))
        const imgs = p.images ?? []
        expect(imgs.length).toBeLessThanOrEqual(4)
        expect(imgs.filter((i) => i.row)).toHaveLength(Math.ceil((n > 3 ? 4 : n + 1) / 2))
        expect(imgs.some((i) => i.character)).toBe(false)
        for (const i of imgs) {
          expect(i.w).toBeLessThanOrEqual(288)
          expect(i.h).toBeLessThanOrEqual(144)
          for (const c of p.containers)
            expect(
              i.x + i.w <= c.x || i.x >= c.x + c.w || i.y + i.h <= c.y || i.y >= c.y + c.h,
            ).toBe(true)
        }
        const raw = pageFor(home(n)).containers
        for (const c of p.containers) {
          expect(overflows(c)).toBe(false)
          if (lang !== 'xx') expect(c.content).toBe(raw.find((r) => r.id === c.id)?.content)
        }
      }
    },
  )

  it('ru: the selected tile keeps the whole name, the cursor never cuts it (bug hunt 29.11)', () => {
    setBigTextSupport(true)
    setLang('ru')
    const names = ['Входящие', 'Поручения']
    const agents = names.map((n, i) => ({ ...tile('a' + i), name: n }))
    for (let at = 0; at <= 2; at++) {
      const p = pageFor(home(2, { agents, tileIndex: at }))
      const t = Object.fromEntries(p.containers.map((c) => [c.name, c.content]))
      for (const [k, n] of names.entries()) expect(t['t' + (k + 1)], `${at}/${n}`).toContain(n)
      expect(t.t3).toContain('Новый агент') // целиком, не «Новый…»
      expect(t.t3).not.toContain('…')
      if (at === 2) expect(t.t3).toContain('▶')
    }
  })
  it.each([0, 1, 2, 3])(
    'ru: a 15-char name and «Всё спокойно» are never cut mid-word (cursor at %i)',
    (at) => {
      setBigTextSupport(true)
      setLang('ru')
      const agents = [
        { ...tile('a0'), name: 'Разбор клиентов' },
        { ...tile('a1'), name: 'Входящие', line: 'Всё спокойно' },
        { ...tile('a2'), name: 'Договоры и ещё' },
      ]
      const p = pageFor(home(3, { agents, tileIndex: at }))
      const t = Object.fromEntries(p.containers.map((c) => [c.name, c.content]))
      for (const k of ['t1', 't2', 't3']) expect(t[k], k).not.toContain('…')
      expect(t.t1).toContain('Разбор')
      expect(t.t1).toContain('клиентов')
      expect(t.t2).toContain('Спокойно')
      for (const c of p.containers) expect(overflows(c), c.name).toBe(false)
      const hint = p.containers.find((c) => c.name === 'hint')
      for (const c of p.containers.filter((c) => /^t\d$/.test(c.name)))
        expect(c.y + c.h, c.name).toBeLessThanOrEqual(hint?.y ?? 244)
    },
  )

  it('«Новый агент» and «Ещё N» are captions under the row (N from data), the plus and the stack are drawn', () => {
    setBigTextSupport(true)
    const p = pageFor(home(5))
    const row = (p.images ?? []).find((i) => i.row)?.row
    expect(row?.cols.map((c) => c.kind)).toEqual(['agent', 'agent', 'more', 'new'])
    const t = Object.fromEntries(p.containers.map((c) => [c.name, c.content]))
    expect(t.t3).toContain(copy.idle.more(3))
    expect(t.t4).toContain(copy.idle.newAgentLabel)
    expect(t.t4).not.toContain('+')
    // 4 колонки по 134 от x=12; текст последней тоже 134, а не остаток
    expect(p.containers.filter((c) => /^t\d$/.test(c.name)).map((c) => [c.x, c.w])).toEqual([
      [12, 134],
      [146, 134],
      [280, 134],
      [414, 134],
    ])
    const plus = shapesOf({ kind: 'new' }) ?? []
    const stack = shapesOf({ kind: 'more' }) ?? []
    for (const r of [...plus, ...stack]) {
      expect(r.x).toBeGreaterThanOrEqual(0)
      expect(r.y).toBeGreaterThanOrEqual(0)
      expect(r.x + r.w).toBeLessThanOrEqual(ROW.size)
      expect(r.y + r.h).toBeLessThanOrEqual(ROW.size)
    }
    expect(JSON.stringify(plus)).not.toBe(JSON.stringify(stack))
  })

  it('swipe and the marquee change only text: the row image spec is identical, no rebuild, no image resend', async () => {
    setBigTextSupport(true)
    let s = home(5)
    const key = (x: AppState) => JSON.stringify(pageFor(x).images)
    const first = key(s)
    const calls: string[] = []
    const bridge: RenderBridge = {
      createStartUpPageContainer: () => Promise.resolve(0 as never),
      rebuildPageContainer: () => (calls.push('rebuild'), Promise.resolve(true)),
      textContainerUpgrade: () => (calls.push('upgrade'), Promise.resolve(true)),
      updateImageRawData: () => (calls.push('image'), Promise.resolve(0 as never)),
    }
    const r = createRenderer(bridge)
    await r.render(s)
    calls.length = 0 // дальше — только свайпы
    for (let i = 0; i < 4; i++) {
      s = reduce(s, { kind: 'gesture', gesture: 'swipe_down' }).state
      s = { ...s, marqueeMs: s.marqueeMs + 400 }
      expect(key(s)).toBe(first)
      await r.render(s)
    }
    expect(calls).not.toContain('rebuild')
    expect(calls).not.toContain('image')
    expect(calls).toContain('upgrade')
    // другие данные (агент перестал ждать → тусклый персонаж) — другой кадр, а значит пересылка
    const calm = { ...s, agents: s.agents.map((a) => ({ ...a, needs_you: 0 })) }
    expect(key(calm)).not.toBe(first)
  })
})

describe("S1' without canvas: the old text version", () => {
  it('«+ Новый агент» and «Ещё N» stay text columns, characters stay separate images', () => {
    setBigTextSupport(false)
    const p = pageFor(home(5))
    const t = p.containers.filter((c) => /^t\d$/.test(c.name))
    expect(t[2]?.content.trim()).toBe(copy.idle.more(3))
    expect(t[3]?.content.trim()).toBe(copy.idle.newAgentRow)
    expect((p.images ?? []).filter((i) => i.character)).toHaveLength(2)
    expect((p.images ?? []).some((i) => i.row)).toBe(false)
  })
})
