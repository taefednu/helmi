import { afterEach, describe, expect, it } from 'vitest'
import { PREVIEW_SCREENS, config } from '../../config'
import { setLang, type Lang } from '../../copy'
import { previewEvents, previewStart } from '../../mocks/preview'
import type { AppEvent } from '../../state/events'
import { initialState, reduce } from '../../state/machine'
import { pageFor } from './index'
import { TONE, caps } from './page'

const now = new Date('2026-11-26T10:05:00Z')
const swipe: AppEvent = { kind: 'gesture', gesture: 'swipe_down' }
const dbl: AppEvent = { kind: 'gesture', gesture: 'double_tap' }
const levels = new Set<number>(Object.values(TONE))

afterEach(() => setLang(config.lang))

describe.each(['en', 'ru'] as const)('tone by role (%s)', (lang: Lang) => {
  it('every container takes its level from TONE by role', () => {
    let seen = 0
    for (const screen of PREVIEW_SCREENS)
      for (const path of [[], [swipe], [dbl, swipe]]) {
        setLang(lang)
        const s = [...previewEvents(screen, now), ...path].reduce(
          (st, e) => reduce(st, e).state,
          initialState(previewStart(screen)),
        )
        setLang(lang)
        for (const c of pageFor(s).containers) {
          const at = `${screen}/${c.name}`
          seen++
          expect(levels.has(c.brightness), at).toBe(true)
          if (c.name === 'hdr') {
            expect(c.brightness, at).toBe(TONE.head)
            expect(c.content, at).toBe(caps(c.content))
          }
          // отсчёт отмены на S5 — главное на экране, он называется hint только по раскладке
          if ((c.name === 'hint' || c.name === 'ftr') && !['sending', 'undoing'].includes(screen))
            expect(c.brightness, at).toBe(TONE.hint)
          if (c.name === 'sel') {
            expect(c.brightness, at).toBe(TONE.sel)
            expect(c.borderWidth, at).toBe(1)
          }
          if (c.name === 'rest') expect(c.brightness, at).toBe(TONE.rest)
          if (c.name === 'rule') expect(c.brightness, at).toBe(TONE.hint)
        }
      }
    expect(seen).toBeGreaterThan(100)
  })
})
