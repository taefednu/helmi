import { describe, expect, it } from 'vitest'
import { PREVIEW_SCREENS } from '../config'
import { initialState, reduce, type AppState } from '../state/machine'
import { lenientMic, previewEvents, previewMic, previewStart } from './preview'

const now = new Date('2026-11-26T10:05:00Z')
const run = (screen: (typeof PREVIEW_SCREENS)[number]): AppState =>
  previewEvents(screen, now).reduce(
    (s, e) => reduce(s, e).state,
    initialState(previewStart(screen)),
  )

describe('preview', () => {
  it.each(PREVIEW_SCREENS)('%s reaches its own screen', (screen) => {
    expect(run(screen).screen).toBe(screen)
  })
  it('listening shows a level, thinking shows 3 steps, failed has a reason', () => {
    expect(run('listening').level).toBeGreaterThan(0)
    expect(run('thinking').steps).toHaveLength(3)
    expect(run('failed').failureText).not.toBe('')
    expect(run('done').doneSummary.length).toBeGreaterThan(0)
  })
  it('previewMic starts without a bridge and reports success', async () => {
    await expect(previewMic.start()).resolves.toBe(true)
    await expect(previewMic.stop()).resolves.toBeUndefined()
  })
  it('lenientMic reports success even when the real mic refuses', async () => {
    const real = { start: () => Promise.resolve(false), stop: () => Promise.resolve() }
    await expect(lenientMic(real).start()).resolves.toBe(true)
  })
})
