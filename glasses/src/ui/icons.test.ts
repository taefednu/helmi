import { describe, expect, it } from 'vitest'
import { ICON_BRIGHTNESS, ICON_NAMES, ICON_SIZES, iconUrl } from './icons'

describe('icons', () => {
  it('every name × size × brightness resolves to an asset', () => {
    for (const n of ICON_NAMES)
      for (const s of ICON_SIZES)
        for (const b of ICON_BRIGHTNESS) expect(iconUrl(n, s, b)).toMatch(/\.png/)
  })
})
