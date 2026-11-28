import { describe, expect, it, vi } from 'vitest'
import { createPhoneFetch } from '../api/phone'
import { installShim, type PhoneHost, type ShimWindow } from './shim'

function setup() {
  const listeners = new Map<string, (e: Event) => void>()
  const raw = vi.fn(() => Promise.resolve(new Response('page')))
  const win: ShimWindow = {
    fetch: raw as unknown as ShimWindow['fetch'],
    document: { addEventListener: (t, cb) => void listeners.set(t, cb) },
  }
  const net = vi.fn(() => Promise.resolve(new Response('ok')))
  const host: PhoneHost = {
    fetch: createPhoneFetch('https://api.test', 'tok', net),
    go: vi.fn(),
    reload: vi.fn(),
    open: vi.fn(),
    google: vi.fn(),
    apiUrl: 'https://api.test',
  }
  installShim(win, host)
  const click = (href: string): { prevented: boolean } => {
    const out = { prevented: false }
    const e = {
      defaultPrevented: false,
      target: { closest: () => ({ getAttribute: () => href }) },
      preventDefault: () => (out.prevented = true),
    }
    listeners.get('click')?.(e as unknown as Event)
    return out
  }
  return { win, raw, net, host, click }
}

describe('phone shim', () => {
  it('rewrites a relative fetch to the absolute API address with Bearer', async () => {
    const { win, net, raw } = setup()
    await win.fetch('/m/api/agents', { method: 'POST' })
    const [url, init] = net.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('https://api.test/m/api/agents')
    expect(new Headers(init.headers).get('authorization')).toBe('Bearer tok')
    expect(raw).not.toHaveBeenCalled()
    await win.fetch('https://other.test/x')
    expect(raw).toHaveBeenCalledOnce()
  })

  it('a click on a "#" link navigates nowhere: with <base> it would leave for the backend root', () => {
    const { host, click } = setup()
    expect(click('#').prevented).toBe(true)
    expect(host.go).not.toHaveBeenCalled()
    expect(host.open).not.toHaveBeenCalled()
  })

  it('a click on a /m link navigates through the plugin', () => {
    const { host, click } = setup()
    expect(click('/m/memory').prevented).toBe(true)
    expect(host.go).toHaveBeenCalledWith('/m/memory')
  })

  it('a click on a /google/ link asks for the one-time browser link, not the bare address', () => {
    const { host, click } = setup()
    expect(click('/google/start').prevented).toBe(true)
    expect(host.google).toHaveBeenCalledOnce()
    expect(host.open).not.toHaveBeenCalled()
  })

  it('a click on a link outside /m opens the browser; helmi has go/reload/open', () => {
    const { win, host, click } = setup()
    click('/somewhere/else')
    expect(host.open).toHaveBeenCalledWith('https://api.test/somewhere/else')
    click('https://drive.google.com/x')
    expect(host.open).toHaveBeenCalledWith('https://drive.google.com/x')
    const h = win.helmi as { go(u: string): void; reload(): void }
    h.go('/m')
    h.reload()
    expect(host.go).toHaveBeenCalledWith('/m')
    expect(host.reload).toHaveBeenCalled()
  })
})
