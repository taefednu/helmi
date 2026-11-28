import { describe, expect, it } from 'vitest'
import { withShim } from './index'

describe('withShim', () => {
  it('puts base and the shim hook first in <head>, before any page script', () => {
    const out = withShim(
      '<html><head><meta charset="utf-8"></head><body><script>x()</script>',
      'https://a.test',
    )
    expect(out.indexOf('<base href="https://a.test/">')).toBeLessThan(out.indexOf('<meta'))
    expect(out.indexOf('__helmiShim')).toBeLessThan(out.indexOf('x()'))
  })

  it('a page without <head> still gets the hook first', () => {
    expect(withShim('<p>hi</p>', 'https://a.test').startsWith('<base ')).toBe(true)
  })
})
