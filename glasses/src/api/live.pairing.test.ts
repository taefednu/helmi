import { describe, expect, it, vi } from 'vitest'
import { createLiveApi } from './live'

describe('pairLoop without a backend', () => {
  it('reports connection=false after 3 failed pair/start and keeps retrying', async () => {
    vi.useFakeTimers()
    const fetch = vi.fn(() => Promise.reject(new Error('down')))
    const api = createLiveApi({
      mode: 'live',
      apiUrl: 'http://x',
      wsUrl: 'ws://x',
      tokens: {
        loadToken: () => Promise.resolve(null),
        saveToken: () => Promise.resolve(),
        clearToken: () => Promise.resolve(),
      },
      fetch,
    })
    const conn = vi.fn()
    const stop = api.connect(
      () => undefined,
      conn,
      () => undefined,
    )
    await vi.advanceTimersByTimeAsync(1_500)
    expect(conn).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1_500)
    expect(conn).toHaveBeenCalledWith(false)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(fetch.mock.calls.length).toBeGreaterThan(4)
    stop()
    vi.useRealTimers()
  })
})

describe('tunnel header', () => {
  it('every request carries ngrok-skip-browser-warning (free ngrok serves browsers an HTML warning page)', async () => {
    vi.useFakeTimers()
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(() =>
      Promise.reject(new Error('down')),
    )
    const api = createLiveApi({
      mode: 'live',
      apiUrl: 'http://x',
      wsUrl: 'ws://x',
      tokens: {
        loadToken: () => Promise.resolve(null),
        saveToken: () => Promise.resolve(),
        clearToken: () => Promise.resolve(),
      },
      fetch,
    })
    const stop = api.connect(
      () => undefined,
      () => undefined,
      () => undefined,
    )
    await vi.advanceTimersByTimeAsync(2_000)
    expect(fetch.mock.calls.length).toBeGreaterThan(0)
    for (const [, init] of fetch.mock.calls)
      expect((init?.headers as Record<string, string>)['ngrok-skip-browser-warning']).toBe('1')
    stop()
    vi.useRealTimers()
  })
})
