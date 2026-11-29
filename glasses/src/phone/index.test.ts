import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PHONE_RETRY_MS } from '../config'
import { phoneCopy } from '../copy'
import { SHIM_SCRIPT } from './shim'
import { createPhone, messageHtml, openGoogle, withShim } from './index'

describe('withShim', () => {
  it('puts base and the shim hook first in <head>, before any page script', () => {
    const out = withShim(
      '<html><head><meta charset="utf-8"></head><body><script>x()</script>',
      'https://a.test',
    )
    expect(out.indexOf('<base href="https://a.test/">')).toBeLessThan(out.indexOf('<meta'))
    expect(out.indexOf(SHIM_SCRIPT)).toBeLessThan(out.indexOf('x()'))
  })

  it('a page without <head> still gets the hook first', () => {
    expect(withShim('<p>hi</p>', 'https://a.test').startsWith('<base ')).toBe(true)
  })
})

describe('phone screen', () => {
  const frame = {
    style: { cssText: '' },
    srcdoc: 'old page',
    attrs: {} as Record<string, string>,
    setAttribute(k: string, v: string) {
      this.attrs[k] = v
    },
    contentWindow: { postMessage: vi.fn() },
    remove: vi.fn(),
  }
  const append = vi.fn()
  let onMessage: (e: { source: unknown; data: unknown }) => void = () => undefined
  beforeEach(() => {
    frame.srcdoc = 'old page'
    frame.remove.mockClear()
    append.mockClear()
    vi.stubGlobal('document', { createElement: () => frame })
    vi.stubGlobal('window', {
      open: vi.fn(),
      addEventListener: (_t: string, cb: typeof onMessage) => (onMessage = cb),
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  const make = (fetch: (url: string) => Promise<Response>, open = vi.fn()) =>
    createPhone({
      apiUrl: 'https://a.test',
      mount: { append } as unknown as HTMLElement,
      fetch: fetch as typeof globalThis.fetch,
      open,
    })
  const settle = () => new Promise((r) => setTimeout(r, 0))

  it('the page frame is sandboxed without same-origin and talks to the plugin by postMessage', async () => {
    const urls: string[] = []
    make((u) => {
      urls.push(u)
      return Promise.resolve(
        u.endsWith('/m/api/status')
          ? new Response(JSON.stringify({ telegram: true, google: false }))
          : new Response('<p>page</p>'),
      )
    }).start('tok')
    await settle()
    expect(frame.attrs.sandbox).toBe('allow-scripts')
    expect(frame.srcdoc).not.toContain('parent.__')
    // a message from another window is ignored; from the frame — the page navigates
    onMessage({ source: {}, data: { helmi: 'go', url: '/m/memory' } })
    await settle()
    expect(urls.at(-1)).toBe('https://a.test/m')
    onMessage({ source: frame.contentWindow, data: { helmi: 'go', url: '/m/memory' } })
    await settle()
    expect(urls.at(-1)).toBe('https://a.test/m/memory')
  })

  it('a failed page load shows the text and a retry button, not the old page', async () => {
    const phone = make(() => Promise.reject(new Error('net')))
    phone.start('tok')
    await settle()
    expect(frame.srcdoc).toContain(phoneCopy().loadFailed)
    expect(frame.srcdoc).toContain(phoneCopy().retry)
    expect(frame.srcdoc).not.toContain('old page')
  })

  it('a 5xx from the tunnel is a load error too', async () => {
    const phone = make(() => Promise.resolve(new Response('bad gateway', { status: 502 })))
    phone.start('tok')
    await settle()
    expect(frame.srcdoc).toContain(phoneCopy().loadFailed)
  })

  it('a user without Telegram starts at the Telegram sign-in, a connected one at /m', async () => {
    const urls: string[] = []
    const run = async (telegram: boolean): Promise<string | undefined> => {
      urls.length = 0
      make((u) => {
        urls.push(u)
        return Promise.resolve(
          u.endsWith('/m/api/status')
            ? new Response(JSON.stringify({ telegram, google: false }))
            : new Response('<p>page</p>'),
        )
      }).start('tok')
      await settle()
      return urls.at(-1)
    }
    expect(await run(false)).toBe('https://a.test/m/telegram')
    expect(await run(true)).toBe('https://a.test/m')
  })

  it('the error screen retries on its own: the backend comes back, the page follows', async () => {
    vi.useFakeTimers()
    try {
      let up = false
      make((u) =>
        !up
          ? Promise.reject(new Error('net'))
          : Promise.resolve(
              u.endsWith('/m/api/status')
                ? new Response(JSON.stringify({ telegram: false, google: false }))
                : new Response('<p>sign in</p>'),
            ),
      ).start('tok')
      await vi.advanceTimersByTimeAsync(0)
      expect(frame.srcdoc).toContain(phoneCopy().loadFailed)
      up = true
      await vi.advanceTimersByTimeAsync(PHONE_RETRY_MS)
      expect(frame.srcdoc).toContain('sign in')
    } finally {
      vi.useRealTimers()
    }
  })

  it('a page the backend answers but the browser cannot open (tg:// redirect) is an error without auto-retry', async () => {
    vi.useFakeTimers()
    try {
      let pages = 0
      make((u) => {
        if (u.endsWith('/m/api/status'))
          return Promise.resolve(new Response(JSON.stringify({ telegram: true, google: false })))
        if (u.endsWith('/m')) return Promise.resolve(new Response('<p>home</p>'))
        pages++
        return Promise.reject(new TypeError('Failed to fetch')) // redirect to a non-http scheme
      }).start('tok')
      await vi.advanceTimersByTimeAsync(0)
      // телефон открылся на /m; страница просит уйти на адрес, который редиректит на tg://
      onMessage({ source: frame.contentWindow, data: { helmi: 'go', url: '/m/telegram/open' } })
      await vi.advanceTimersByTimeAsync(0)
      expect(frame.srcdoc).toContain(phoneCopy().loadFailed)
      await vi.advanceTimersByTimeAsync(PHONE_RETRY_MS * 3)
      expect(pages).toBe(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('401 on the status or on a page means the token is dead: report once, no retries, no page', async () => {
    vi.useFakeTimers()
    try {
      for (const only of ['status', 'page']) {
        const onUnauthorized = vi.fn()
        let calls = 0
        frame.srcdoc = 'old page'
        createPhone({
          apiUrl: 'https://a.test',
          mount: { append: () => undefined } as unknown as HTMLElement,
          onUnauthorized,
          fetch: ((u: string) => {
            calls++
            const isStatus = u.endsWith('/m/api/status')
            return Promise.resolve(
              isStatus && only === 'page'
                ? new Response(JSON.stringify({ telegram: true, google: false }))
                : new Response('{}', { status: 401 }),
            )
          }) as typeof globalThis.fetch,
        }).start('tok')
        await vi.advanceTimersByTimeAsync(PHONE_RETRY_MS * 3)
        expect(onUnauthorized).toHaveBeenCalledTimes(1)
        expect(calls).toBe(only === 'status' ? 1 : 2)
        expect(frame.srcdoc).toBe('old page')
      }
    } finally {
      vi.useRealTimers()
    }
  })

  it('say() puts one phrase on the screen; reset() empties it and a late page cannot come back', async () => {
    let release: (r: Response) => void = () => undefined
    const phone = make((u) =>
      u.endsWith('/m/api/status')
        ? Promise.resolve(new Response(JSON.stringify({ telegram: true, google: false })))
        : new Promise<Response>((r) => (release = r)),
    )
    phone.start('tok')
    await settle()
    phone.say('Too <many>')
    expect(frame.srcdoc).toContain('Too &#60;many&#62;')
    phone.reset()
    expect(frame.remove).toHaveBeenCalledTimes(1)
    release(new Response('<p>late page of the old user</p>'))
    await settle()
    expect(frame.srcdoc).toContain('Too')
    expect(append).toHaveBeenCalledTimes(1)
  })

  it('no iframe until a token: a window alive since load kills the plugin fetch in the Windows simulator (29.11)', async () => {
    const phone = make(() => Promise.resolve(new Response(JSON.stringify({ telegram: true }))))
    expect(append).not.toHaveBeenCalled()
    phone.reset()
    expect(append).not.toHaveBeenCalled()
    phone.start('tok')
    await settle()
    expect(append).toHaveBeenCalledTimes(1)
  })
})

describe('Google from the plugin', () => {
  it('asks the backend for a one-time link with the token and opens it in the browser', async () => {
    const open = vi.fn()
    const fetch = vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify({ url: 'https://a.test/m?k=1&next=/google/start' })),
      ),
    )
    await openGoogle(fetch as never, open)
    expect(fetch).toHaveBeenCalledWith('/m/api/google/link')
    expect(open).toHaveBeenCalledWith('https://a.test/m?k=1&next=/google/start')
  })

  it('a refused link opens nothing', async () => {
    const open = vi.fn()
    await openGoogle(() => Promise.resolve(new Response('', { status: 401 })), open)
    expect(open).not.toHaveBeenCalled()
  })

  it('messageHtml escapes the phrase', () => {
    expect(messageHtml('<b>')).not.toContain('<b>')
  })
})
