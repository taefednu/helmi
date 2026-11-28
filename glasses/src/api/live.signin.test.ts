import { describe, expect, it, vi } from 'vitest'
import { createLiveApi, type WsLike } from './live'

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status })

function setup(fetch: (url: string, init?: RequestInit) => Promise<Response>) {
  const saveToken = vi.fn(() => Promise.resolve())
  const onRefused = vi.fn()
  const sockets: string[] = []
  const sock: WsLike = {
    readyState: 0,
    send: () => undefined,
    close: () => undefined,
    onmessage: null,
    onclose: null,
    onerror: null,
  }
  const api = createLiveApi({
    mode: 'live',
    apiUrl: 'http://x',
    wsUrl: 'ws://x/ws',
    tokens: {
      loadToken: () => Promise.resolve(null),
      saveToken,
      clearToken: () => Promise.resolve(),
    },
    signin: { onRefused },
    createSocket: (url) => {
      sockets.push(url)
      return sock
    },
    fetch,
  })
  return { api, saveToken, onRefused, sockets }
}

describe('plugin sign-in without a code', () => {
  it('no token: POST /api/plugin/signin, the token is saved and the socket opens with it; no pairing code', async () => {
    vi.useFakeTimers()
    const fetch = vi.fn((url: string) =>
      Promise.resolve(
        url.endsWith('/api/plugin/signin') ? json(201, { token: 'T1' }) : json(404, {}),
      ),
    )
    const { api, saveToken, onRefused, sockets } = setup(fetch)
    const stop = api.connect(
      () => undefined,
      () => undefined,
      () => undefined,
    )
    await vi.advanceTimersByTimeAsync(100)
    expect(saveToken).toHaveBeenCalledWith('T1')
    expect(sockets[0]).toContain('token=T1')
    expect(fetch.mock.calls.map((c) => c[0])).toEqual(['http://x/api/plugin/signin'])
    expect(onRefused).not.toHaveBeenCalled()
    stop()
    vi.useRealTimers()
  })

  it('429 rate_limited: the phone is told, then the pairing code is requested as before', async () => {
    vi.useFakeTimers()
    const fetch = vi.fn((url: string) =>
      Promise.resolve(
        url.endsWith('/api/plugin/signin')
          ? json(429, { code: 'rate_limited' })
          : json(200, { pair_id: 'p', code: '123456' }),
      ),
    )
    const { api, saveToken, onRefused } = setup(fetch)
    const pairing = vi.fn()
    const stop = api.connect(
      () => undefined,
      () => undefined,
      pairing,
    )
    await vi.advanceTimersByTimeAsync(100)
    expect(onRefused).toHaveBeenCalledWith('rate_limited')
    expect(saveToken).not.toHaveBeenCalled()
    expect(pairing).toHaveBeenCalledWith({ code: '123456', url: 'http://x/pair' })
    stop()
    vi.useRealTimers()
  })

  it('429 full is told apart from rate_limited', async () => {
    vi.useFakeTimers()
    const fetch = vi.fn(() => Promise.resolve(json(429, { code: 'full' })))
    const { api, onRefused } = setup(fetch)
    const stop = api.connect(
      () => undefined,
      () => undefined,
      () => undefined,
    )
    await vi.advanceTimersByTimeAsync(100)
    expect(onRefused).toHaveBeenCalledWith('full')
    stop()
    vi.useRealTimers()
  })
})
