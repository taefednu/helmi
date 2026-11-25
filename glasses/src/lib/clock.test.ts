import { describe, expect, it } from 'vitest'
import { createClock } from './clock'

const demo = new Date('2026-11-25T10:00:00+05:00')

describe('clock', () => {
  it('mock: frozen at demoNow', () => {
    let t = 0
    const now = createClock('mock', demo, () => t)
    t = 5000
    expect(now().getTime()).toBe(demo.getTime())
  })

  it('replay: runs from the server clock of the latest hello, not demoNow', () => {
    let t = 1_000_000
    const now = createClock('replay', demo, () => t)
    now.sync('2026-12-01T00:00:00Z')
    expect(now().toISOString()).toBe('2026-12-01T00:00:00.000Z')
    t += 90_000
    expect(now().toISOString()).toBe('2026-12-01T00:01:30.000Z')
    now.sync('2026-12-01T01:00:00Z')
    expect(now().toISOString()).toBe('2026-12-01T01:00:00.000Z')
  })

  it('mock and live ignore sync', () => {
    const m = createClock('mock', demo)
    m.sync('2026-12-01T00:00:00Z')
    expect(m().getTime()).toBe(demo.getTime())
    const l = createClock('live', demo)
    l.sync('2030-01-01T00:00:00Z')
    expect(Math.abs(l().getTime() - Date.now())).toBeLessThan(1000)
  })

  it('live: the wall clock', () => {
    const d = createClock('live', demo)().getTime()
    expect(Math.abs(d - Date.now())).toBeLessThan(1000)
  })
})
