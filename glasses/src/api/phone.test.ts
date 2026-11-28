import { describe, expect, it, vi } from 'vitest'
import { createPhoneFetch, isPhonePath } from './phone'

describe('phone fetch', () => {
  it('goes to the absolute API address with Bearer and the tunnel header', async () => {
    const f = vi.fn(() => Promise.resolve(new Response('ok')))
    await createPhoneFetch(
      'https://api.test',
      'tok',
      f,
    )('/m/api/agents', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
    })
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    const h = new Headers(init.headers)
    expect(url).toBe('https://api.test/m/api/agents')
    expect(init.method).toBe('PUT')
    expect(h.get('authorization')).toBe('Bearer tok')
    expect(h.get('ngrok-skip-browser-warning')).toBe('1')
    expect(h.get('content-type')).toBe('application/json')
  })

  it('refuses a path outside /m (the token goes nowhere else)', async () => {
    const f = vi.fn()
    await expect(createPhoneFetch('https://api.test', 'tok', f)('/api/queue')).rejects.toThrow()
    expect(f).not.toHaveBeenCalled()
    expect(['/m', '/m/x', '/m?k=1', '/mx', '/google/start'].map(isPhonePath)).toEqual([
      true,
      true,
      true,
      false,
      false,
    ])
  })
})
