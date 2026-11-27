import { describe, expect, it } from 'vitest'
import { initialState } from '../../state/machine'
import { characterData } from '../characters'
import { pageFor } from './index'

describe('S21 resting', () => {
  it('has the sleeping postman picture, one input, at most 4 images', () => {
    const base = initialState('idle')
    const p = pageFor({ ...base, status: { ...base.status, agent: 'resting' } })
    expect(p.images?.length).toBe(1)
    expect(p.images?.[0]?.character).toMatchObject({ name: 'postman', frame: 'sleep' })
    expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
    const ch = p.images?.[0]?.character
    expect(ch && characterData(ch, 'dim').length).toBeGreaterThan(50)
  })
})
