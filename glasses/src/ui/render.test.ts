import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RenderBridge } from './render'
import { createRenderer } from './render'
import { initialState, type AppState } from '../state/machine'
import { mk, SECRET } from './fixtures'

function fake() {
  const calls: string[] = []
  let active = 0
  let maxActive = 0
  const gate = { hold: null as Promise<void> | null }
  const run = async <T>(name: string, v: T, arg: unknown): Promise<T> => {
    active++
    maxActive = Math.max(maxActive, active)
    calls.push(name)
    args.push(arg)
    if (gate.hold) await gate.hold
    await Promise.resolve()
    active--
    return v
  }
  const args: unknown[] = []
  const result = { create: 0 as number, ok: true }
  const bridge: RenderBridge = {
    createStartUpPageContainer: (c) => run('create', result.create, c) as never,
    rebuildPageContainer: (c) => run('rebuild', result.ok, c),
    textContainerUpgrade: (c) => run('upgrade', result.ok, c),
  }
  return { bridge, calls, args, gate, result, max: () => maxActive }
}

const idle = (over: Partial<AppState> = {}): AppState => ({ ...initialState('idle'), ...over })
const listening = (level: number): AppState => ({
  ...initialState('idle'),
  screen: 'listening',
  level,
  listening: { via: 'hold', purpose: 'command', returnTo: 'idle' },
})

afterEach(() => vi.restoreAllMocks())

describe('renderer', () => {
  it('first render creates the page with menu', async () => {
    const f = fake()
    await createRenderer(f.bridge).render(idle())
    expect(f.calls).toEqual(['create'])
    const page = f.args[0] as { containerTotalNum: number; menuObject?: { menuItems: unknown[] } }
    expect(page.containerTotalNum).toBe(6) // hdr, time, одна колонка, «+ Новый агент», ftr + персонаж
    expect(page.menuObject?.menuItems.length).toBe(4)
  })

  it('same layout: only changed containers are upgraded', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    await r.render(listening(0))
    await r.render(listening(0))
    expect(f.calls).toEqual(['create'])
    await r.render(listening(1))
    expect(f.calls).toEqual(['create', 'upgrade'])
    expect((f.args[1] as { containerID: number }).containerID).toBe(94)
  })

  it('layout change rebuilds, with menu only where the screen has one', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    await r.render(listening(0))
    await r.render(idle())
    await r.render(idle({ queue: [mk(1)], screen: 'card', cardId: 'c1' }))
    expect(f.calls).toEqual(['create', 'rebuild', 'rebuild'])
    expect((f.args[1] as { menuObject?: unknown }).menuObject).toBeDefined()
    expect((f.args[2] as { menuObject?: unknown }).menuObject).toBeDefined()
    await r.render(listening(0))
    expect((f.args[3] as { menuObject?: unknown }).menuObject).toBeUndefined()
  })

  it('menu label change forces rebuild even if containers are identical', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    const card = (agent: 'live' | 'paused'): AppState => {
      const s = idle({ screen: 'card', queue: [mk(1)], cardId: 'c1' })
      return { ...s, status: { ...s.status, agent } }
    }
    await r.render(card('live'))
    await r.render(card('paused'))
    expect(f.calls).toEqual(['create', 'rebuild'])
  })

  it('serializes bridge calls and drops intermediate states', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    let release!: () => void
    f.gate.hold = new Promise((res) => (release = res))
    const p1 = r.render(listening(0))
    await new Promise((res) => setTimeout(res, 0)) // create уже в полёте, держится на gate
    expect(f.calls).toEqual(['create'])
    const p2 = r.render(listening(0.3))
    const p3 = r.render(listening(1))
    release()
    f.gate.hold = null
    await Promise.all([p1, p2, p3])
    // create (state 0), затем только последнее состояние; среднее отброшено
    expect(f.calls).toEqual(['create', 'upgrade'])
    expect(f.max()).toBe(1)
  })

  it('failed create is retried; failure log has no card text', async () => {
    const f = fake()
    const err = vi.spyOn(console, 'error').mockImplementation(() => {})
    const r = createRenderer(f.bridge)
    const s = idle({ screen: 'card', queue: [mk(1, { gist: SECRET })], cardId: 'c1' })
    f.result.create = 2
    await r.render(s)
    f.result.create = 0
    await r.render(s)
    expect(f.calls).toEqual(['create', 'create'])
    f.result.ok = false
    await r.render(idle())
    f.result.ok = true
    await r.render(idle())
    expect(f.calls).toEqual(['create', 'create', 'rebuild', 'rebuild'])
    const logged = JSON.stringify(err.mock.calls)
    expect(logged).toContain('create')
    expect(logged).not.toContain(SECRET)
  })

  it('create answers 1 after a plugin reload: the page is rebuilt over the existing container', async () => {
    const f = fake()
    const r = createRenderer(f.bridge)
    f.result.create = 1
    await r.render(idle())
    expect(f.calls).toEqual(['create', 'rebuild'])
    await r.render(idle())
    expect(f.calls).toEqual(['create', 'rebuild']) // created: no second create
  })

  it('a thrown bridge error does not break later renders', async () => {
    const f = fake()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    let boom = true
    const bridge: RenderBridge = {
      ...f.bridge,
      createStartUpPageContainer: (c) => {
        if (boom) return Promise.reject(new Error(SECRET))
        return f.bridge.createStartUpPageContainer(c)
      },
    }
    const r = createRenderer(bridge)
    await r.render(idle())
    boom = false
    await r.render(idle())
    expect(f.calls).toEqual(['create'])
  })
})
