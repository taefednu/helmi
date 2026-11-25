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

  it('replay: runs on from demoNow, not the wall clock', () => {
    let t = 100
    const now = createClock('replay', demo, () => t)
    expect(now().getTime()).toBe(demo.getTime())
    t = 100 + 90_000
    expect(now().getTime()).toBe(demo.getTime() + 90_000)
  })

  it('live: the wall clock', () => {
    const d = createClock('live', demo)().getTime()
    expect(Math.abs(d - Date.now())).toBeLessThan(1000)
  })
})
