import { describe, expect, it, vi } from 'vitest'
import { createPhoneFetch } from '../api/phone'
import { handleShimMessage, SHIM_SCRIPT, type PhoneHost } from './shim'

function hostOf(): { host: PhoneHost; net: ReturnType<typeof vi.fn> } {
  const net = vi.fn(() => Promise.resolve(new Response('ok', { status: 201 })))
  const host: PhoneHost = {
    fetch: createPhoneFetch('https://api.test', 'tok', net as unknown as typeof fetch),
    go: vi.fn(),
    reload: vi.fn(),
    open: vi.fn(),
    google: vi.fn(),
    apiUrl: 'https://api.test',
  }
  return { host, net }
}

/** Скрипт iframe на пустышке окна; `toParent` — то, что он шлёт в plugin. */
function page() {
  const listeners = new Map<string, (e: unknown) => void>()
  const parent = { postMessage: vi.fn() }
  const native = vi.fn(() => Promise.resolve(new Response('native')))
  const win = {
    parent,
    fetch: native,
    addEventListener: (t: string, cb: (e: unknown) => void) => void listeners.set(t, cb),
    document: {
      addEventListener: (t: string, cb: (e: unknown) => void) => void listeners.set(t, cb),
    },
  } as Record<string, unknown>
  new Function('window', SHIM_SCRIPT)(win)
  const click = (href: string): { prevented: boolean } => {
    const out = { prevented: false }
    listeners.get('click')?.({
      defaultPrevented: false,
      target: { closest: () => ({ getAttribute: () => href }) },
      preventDefault: () => (out.prevented = true),
    })
    return out
  }
  const sent = (): unknown[] => parent.postMessage.mock.calls.map((c) => c[0])
  const receive = (data: unknown) => listeners.get('message')?.({ source: parent, data })
  return { win, native, click, sent, receive, listeners }
}

describe('phone shim: plugin side', () => {
  it('a fetch from the page goes out with Bearer and the answer comes back', async () => {
    const { host, net } = hostOf()
    const reply = vi.fn()
    await handleShimMessage(
      host,
      {
        helmi: 'fetch',
        id: 7,
        url: '/m/api/agents',
        init: { method: 'POST', headers: [['x-a', '1']] },
      },
      reply,
    )
    const [url, init] = net.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('https://api.test/m/api/agents')
    expect(new Headers(init.headers).get('authorization')).toBe('Bearer tok')
    expect(new Headers(init.headers).get('x-a')).toBe('1')
    expect(reply).toHaveBeenCalledWith(
      expect.objectContaining({ helmi: 'res', id: 7, status: 201 }),
    )
  })

  it('a path outside /m never gets the token: the page gets an error', async () => {
    const { host, net } = hostOf()
    const reply = vi.fn()
    await handleShimMessage(
      host,
      { helmi: 'fetch', id: 1, url: '/api/secret', init: { headers: [] } },
      reply,
    )
    expect(net).not.toHaveBeenCalled()
    expect(reply).toHaveBeenCalledWith({ helmi: 'res', id: 1, error: true })
  })

  it('a form from the page is rebuilt as FormData', async () => {
    const { host, net } = hostOf()
    await handleShimMessage(
      host,
      {
        helmi: 'fetch',
        id: 2,
        url: '/m/api/files',
        init: { method: 'POST', headers: [], body: { form: [['f', new Blob(['x'])]] } },
      },
      vi.fn(),
    )
    const init = net.mock.calls[0]?.[1] as RequestInit
    expect(init.body).toBeInstanceOf(FormData)
  })

  it('links: /m is navigation, /google/ asks for the one-time link, the rest goes to the browser', async () => {
    const { host } = hostOf()
    const link = (href: string) => handleShimMessage(host, { helmi: 'link', href }, vi.fn())
    await link('/m/memory')
    expect(host.go).toHaveBeenCalledWith('/m/memory')
    await link('/google/start')
    expect(host.google).toHaveBeenCalledOnce()
    expect(host.open).not.toHaveBeenCalled()
    await link('/somewhere/else')
    expect(host.open).toHaveBeenCalledWith('https://api.test/somewhere/else')
    await link('https://drive.google.com/x')
    expect(host.open).toHaveBeenCalledWith('https://drive.google.com/x')
  })

  it('go, reload, retry; open takes only http(s); junk is ignored', async () => {
    const { host } = hostOf()
    const retry = vi.fn()
    await handleShimMessage(host, { helmi: 'go', url: '/m' }, vi.fn())
    await handleShimMessage(host, { helmi: 'reload' }, vi.fn())
    await handleShimMessage(host, { helmi: 'retry' }, vi.fn(), retry)
    await handleShimMessage(host, { helmi: 'open', url: 'javascript:alert(1)' }, vi.fn())
    await handleShimMessage(host, { nope: 1 }, vi.fn())
    expect(host.go).toHaveBeenCalledWith('/m')
    expect(host.reload).toHaveBeenCalledOnce()
    expect(retry).toHaveBeenCalledOnce()
    expect(host.open).not.toHaveBeenCalled()
  })
})

describe('phone shim: script inside the iframe', () => {
  it('a relative fetch becomes a message to the plugin; the reply resolves it; other URLs stay native', async () => {
    const { win, native, sent, receive } = page()
    const p = (win.fetch as typeof fetch)('/m/api/x', {
      method: 'PUT',
      headers: { a: 'b' },
      body: '{}',
    })
    expect(sent()[0]).toMatchObject({
      helmi: 'fetch',
      url: '/m/api/x',
      init: { method: 'PUT', headers: [['a', 'b']], body: '{}' },
    })
    receive({
      helmi: 'res',
      id: 1,
      status: 200,
      statusText: 'OK',
      headers: [],
      body: new TextEncoder().encode('hi').buffer,
    })
    expect(await (await p).text()).toBe('hi')
    await (win.fetch as typeof fetch)('https://other.test/x')
    expect(native).toHaveBeenCalledOnce()
  })

  it('an error reply rejects like a network failure; a reply from another window is ignored', async () => {
    const { win, listeners, receive } = page()
    const p = (win.fetch as typeof fetch)('/m/api/x')
    listeners.get('message')?.({
      source: {},
      data: { helmi: 'res', id: 1, status: 200, headers: [], body: null },
    })
    receive({ helmi: 'res', id: 1, error: true })
    await expect(p).rejects.toThrow('Failed to fetch')
  })

  it('a click on a link goes to the plugin; page-local links are left alone; window.helmi posts go/reload/open', () => {
    const { win, click, sent } = page()
    expect(click('/m/memory').prevented).toBe(true)
    expect(click('#top').prevented).toBe(true) // «#»: никуда, иначе <base> увёл бы на корень бэкенда
    expect(click('#').prevented).toBe(true)
    expect(click('page.html').prevented).toBe(false)
    expect(click('https://drive.google.com/x').prevented).toBe(true)
    const h = win.helmi as { go(u: string): void; reload(): void; open(u: string): void }
    h.go('/m')
    h.reload()
    expect(sent()).toEqual([
      { helmi: 'link', href: '/m/memory' },
      { helmi: 'link', href: 'https://drive.google.com/x' },
      { helmi: 'go', url: '/m' },
      { helmi: 'reload' },
    ])
  })

  it('does not touch parent properties: only parent.postMessage (cross-origin safe)', () => {
    expect(SHIM_SCRIPT).not.toMatch(/parent\.(?!postMessage)\w/)
    expect(SHIM_SCRIPT).not.toMatch(/\bp\.(?!postMessage)\w/)
  })
})
