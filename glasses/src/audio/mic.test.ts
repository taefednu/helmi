import type { EvenHubEvent } from '@evenrealities/even_hub_sdk'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMic, rms, type MicBridge } from './mic'

const pcm = (...samples: number[]) => new Uint8Array(new Int16Array(samples).buffer)

function fake(audioControl: MicBridge['audioControl'] = async () => true) {
  let handler: ((e: EvenHubEvent) => void) | null = null
  const calls: Array<[boolean, unknown?]> = []
  const bridge: MicBridge = {
    audioControl: (open, src) => {
      calls.push([open, src])
      return audioControl(open, src)
    },
    onEvenHubEvent: (cb) => {
      handler = cb
      return () => {
        handler = null
      }
    },
  }
  const emit = (audioPcm: Uint8Array) => handler?.({ audioEvent: { audioPcm } } as EvenHubEvent)
  return { bridge, calls, emit, subscribed: () => handler !== null }
}

describe('rms', () => {
  it('computes normalized RMS', () => {
    expect(rms(pcm(16384, -16384))).toBeCloseTo(0.5)
    expect(rms(pcm(-32768))).toBe(1)
    expect(rms(pcm(0, 0))).toBe(0)
  })
  it('handles empty and odd lengths', () => {
    expect(rms(new Uint8Array(0))).toBe(0)
    expect(rms(new Uint8Array(1))).toBe(0)
    const odd = new Uint8Array([...pcm(16384), 7])
    expect(rms(odd)).toBeCloseTo(0.5)
  })
  it('respects byteOffset', () => {
    const sub = new Uint8Array([9, 9, ...pcm(16384)]).subarray(2)
    expect(rms(sub)).toBeCloseTo(0.5)
  })
})

describe('createMic', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('starts glasses mic, forwards frames, throttles level to 5/s', async () => {
    const f = fake()
    const frames: Uint8Array[] = []
    const levels: number[] = []
    const mic = createMic(
      f.bridge,
      (p) => frames.push(p),
      (l) => levels.push(l),
    )
    expect(await mic.start()).toBe(true)
    expect(f.calls).toEqual([[true, 'glasses']])
    for (let i = 0; i < 6; i++) {
      f.emit(pcm(16384, 16384))
      vi.advanceTimersByTime(100)
    }
    expect(frames).toHaveLength(6)
    expect(levels).toHaveLength(3)
    expect(levels[0]).toBeCloseTo(0.5)
  })

  it('start twice is idempotent', async () => {
    const f = fake()
    const mic = createMic(
      f.bridge,
      () => {},
      () => {},
    )
    await mic.start()
    expect(await mic.start()).toBe(true)
    expect(f.calls).toHaveLength(1)
  })

  it('ignores empty frames and frames after stop', async () => {
    const f = fake()
    const onFrame = vi.fn()
    const mic = createMic(f.bridge, onFrame, () => {})
    await mic.start()
    f.emit(new Uint8Array(0))
    expect(onFrame).not.toHaveBeenCalled()
    await mic.stop()
    f.emit(pcm(1000))
    expect(onFrame).not.toHaveBeenCalled()
    expect(f.calls.at(-1)).toEqual([false, undefined])
    expect(f.subscribed()).toBe(false)
  })

  it('stop without start does nothing; restart works', async () => {
    const f = fake()
    const onFrame = vi.fn()
    const mic = createMic(f.bridge, onFrame, () => {})
    await mic.stop()
    expect(f.calls).toHaveLength(0)
    await mic.start()
    await mic.stop()
    await mic.start()
    f.emit(pcm(1000))
    expect(onFrame).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['false', async () => false],
    ['reject', async () => Promise.reject(new Error('boom'))],
  ])('audioControl %s -> level 0, start false, no subscription', async (_n, ctl) => {
    const f = fake(ctl)
    const onLevel = vi.fn()
    const mic = createMic(f.bridge, () => {}, onLevel)
    expect(await mic.start()).toBe(false)
    expect(onLevel).toHaveBeenCalledWith(0)
    expect(f.subscribed()).toBe(false)
  })
})
