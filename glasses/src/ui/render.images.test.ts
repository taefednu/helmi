import { ImageRawDataUpdateResult } from '@evenrealities/even_hub_sdk'
import { describe, expect, it } from 'vitest'
import { initialState } from '../state/machine'
import { createRenderer, type RenderBridge } from './render'
import type { PageSpec } from './screens'

const page = (content: string, icon: 'errands' | 'clients' = 'errands'): PageSpec => ({
  menu: false,
  containers: [
    {
      id: 2,
      name: 'main',
      x: 0,
      y: 40,
      w: 576,
      h: 200,
      content,
      capture: true,
      brightness: 3,
      padding: 4,
    },
  ],
  images: [{ id: 1, name: 'icon', x: 4, y: 6, w: 20, h: 20, icon, tone: 'dim' }],
})

function fake(withImages: boolean) {
  const calls: string[] = []
  const args: unknown[] = []
  const sent: { containerID?: number; imageData?: unknown }[] = []
  const bridge: RenderBridge = {
    createStartUpPageContainer: (c) => {
      calls.push('create')
      args.push(c)
      return Promise.resolve(0 as never)
    },
    rebuildPageContainer: () => {
      calls.push('rebuild')
      return Promise.resolve(true)
    },
    textContainerUpgrade: () => {
      calls.push('upgrade')
      return Promise.resolve(true)
    },
    ...(withImages && {
      updateImageRawData: (d) => {
        calls.push('image')
        sent.push(d)
        return Promise.resolve(ImageRawDataUpdateResult.success)
      },
    }),
  }
  return { calls, args, sent, bridge }
}

const s = initialState('idle')

describe('renderer: images', () => {
  it('create has the image container (counted) and sends its data afterwards', async () => {
    const f = fake(true)
    await createRenderer(f.bridge, () => page('a')).render(s)
    expect(f.calls).toEqual(['create', 'image'])
    const c = f.args[0] as { containerTotalNum: number; imageObject: { containerID: number }[] }
    expect(c.containerTotalNum).toBe(2)
    expect(c.imageObject.map((i) => i.containerID)).toEqual([1])
    expect(f.sent[0]?.containerID).toBe(1)
    expect(typeof f.sent[0]?.imageData).toBe('string')
  })

  it('text-only change does not resend the image; another icon rebuilds and resends', async () => {
    const f = fake(true)
    let p = page('a')
    const r = createRenderer(f.bridge, () => p)
    await r.render(s)
    p = page('b')
    await r.render(s)
    expect(f.calls).toEqual(['create', 'image', 'upgrade'])
    p = page('b', 'clients')
    await r.render(s)
    expect(f.calls).toEqual(['create', 'image', 'upgrade', 'rebuild', 'image'])
  })

  it('a bridge without updateImageRawData still renders text', async () => {
    const f = fake(false)
    await createRenderer(f.bridge, () => page('a')).render(s)
    expect(f.calls).toEqual(['create'])
  })

  it('a failed image update is logged once and does not trigger rebuild loops', async () => {
    const f = fake(true)
    const bridge: RenderBridge = {
      ...f.bridge,
      updateImageRawData: () => {
        f.calls.push('image')
        return Promise.resolve(ImageRawDataUpdateResult.imageException)
      },
    }
    const r = createRenderer(bridge, () => page('a'))
    for (let i = 0; i < 5; i++) await r.render(s)
    expect(f.calls).toEqual(['create', 'image'])
  })

  const builtPage = (): PageSpec => ({
    ...page('a'),
    images: [
      {
        id: 7,
        name: 'char',
        x: 12,
        y: 12,
        w: 128,
        h: 128,
        character: { name: 'rookie', frame: 'idle', size: 128 },
        built: { head: 'round' },
        tone: 'bright',
      },
    ],
  })

  it('a built avatar: the backend PNG goes to the glasses; without it the fallback hero', async () => {
    const f = fake(true)
    const asked: unknown[] = []
    const ok = createRenderer(f.bridge, builtPage, (parts, size, tone) => {
      asked.push([parts, size, tone])
      return Promise.resolve('BASE64PNG')
    })
    await ok.render(s)
    expect(asked).toEqual([[{ head: 'round' }, 128, 'bright']])
    expect(f.sent[0]?.imageData).toBe('BASE64PNG')
    for (const fail of [() => Promise.resolve(null), () => Promise.reject(new Error('net'))]) {
      const g = fake(true)
      await createRenderer(g.bridge, builtPage, fail).render(s)
      expect(g.sent[0]?.imageData).toEqual(expect.any(String))
      expect(g.sent[0]?.imageData).not.toBe('BASE64PNG')
    }
  })

  it('a built avatar is fetched once per page build, not on every text upgrade', async () => {
    const f = fake(true)
    let n = 0
    const r = createRenderer(
      f.bridge,
      () => builtPage(),
      () => (n++, Promise.resolve('X')),
    )
    for (let i = 0; i < 4; i++) await r.render(s)
    expect(n).toBe(1)
  })
})
