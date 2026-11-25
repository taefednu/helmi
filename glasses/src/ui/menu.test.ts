import { describe, expect, it } from 'vitest'
import { isMenuNameWithinLimit, isValidMenuItemID } from '@evenrealities/even_hub_sdk'
import { initialState } from '../state/machine'
import { menuIds, menuItems } from './menu'

describe('menu', () => {
  it('toggles pause/resume by agent status', () => {
    const live = menuItems(initialState()).map((i) => i.itemName)
    expect(live).toEqual(['Command', 'Pause agent', 'Clear queue', 'Refresh'])
    const s = initialState()
    const paused = menuItems({ ...s, status: { ...s.status, agent: 'paused' } }).map(
      (i) => i.itemName,
    )
    expect(paused[1]).toBe('Resume agent')
  })

  it('ids valid, unique, mapped back to actions', () => {
    const s = initialState()
    for (const agent of ['live', 'paused'] as const) {
      const items = menuItems({ ...s, status: { ...s.status, agent } })
      expect(new Set(items.map((i) => i.itemID)).size).toBe(items.length)
      for (const i of items) {
        expect(isValidMenuItemID(i.itemID)).toBe(true)
        expect(isMenuNameWithinLimit(i.itemName)).toBe(true)
        expect(i.itemName.length).toBeLessThanOrEqual(16)
        expect(menuIds[i.itemID]).toBeDefined()
      }
    }
    expect(menuIds[2]).toBe('pause')
    expect(menuIds[3]).toBe('resume')
  })
})
