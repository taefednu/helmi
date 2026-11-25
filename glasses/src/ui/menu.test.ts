import { describe, expect, it } from 'vitest'
import { isMenuNameWithinLimit, isValidMenuItemID } from '@evenrealities/even_hub_sdk'
import { copy } from '../copy'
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

  it('Show photo to AI: only on CARD with a pending card that has a photo', () => {
    const base = initialState()
    const card = (over = {}) => ({
      id: '1',
      version: 1,
      status: 'pending' as const,
      created_at: '2026-11-26T10:00:00Z',
      source: 'incoming' as const,
      from: 'A',
      gist: 'g',
      proposal: 'p',
      preview: 'v',
      actions: [],
      ...over,
    })
    const on = (c: ReturnType<typeof card>, screen: 'card' | 'idle' = 'card') => ({
      ...base,
      screen,
      queue: [c],
      cardId: c.id,
    })
    const names = (s: ReturnType<typeof on>) => menuItems(s).map((i) => i.itemName)
    expect(names(on(card({ has_photo: true })))).toEqual([
      copy.menu.look,
      'Command',
      'Pause agent',
      'Clear queue',
      'Refresh',
    ])
    expect(names(on(card()))).not.toContain(copy.menu.look)
    expect(names(on(card({ has_photo: true }), 'idle'))).not.toContain(copy.menu.look)
    expect(names(on(card({ has_photo: true, status: 'approved' })))).not.toContain(copy.menu.look)
    expect(menuIds[6]).toBe('look')
    for (const i of menuItems(on(card({ has_photo: true })))) {
      expect(isValidMenuItemID(i.itemID)).toBe(true)
      expect(isMenuNameWithinLimit(i.itemName)).toBe(true)
    }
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
