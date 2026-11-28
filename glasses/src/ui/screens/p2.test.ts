import { describe, expect, it } from 'vitest'
import { initialState } from '../../state/machine'
import { failedScreen } from './failed'
import { messagePage } from './layout'
import { offlineScreen } from './offline'
import { sendingScreen } from './sending'

const texts = (p: { containers: { content: string }[] }): string[] =>
  p.containers.map((c) => c.content)

describe('P2 аудита 28.11', () => {
  it('#11: во время отмены нет «Отправлено», есть подсказка отмены', () => {
    const s = { ...initialState(), screen: 'sending' as const, undoing: true }
    const joined = texts(sendingScreen(s)).join('|')
    expect(joined).not.toMatch(/Sent:|Отправлено:/)
    expect(joined).toMatch(/Undoing|Отменяю/)
  })
  it('#12: у offline и failed без повтора есть подсказка выхода', () => {
    const o = texts(offlineScreen(initialState()))
    expect(o.some((t) => /close|закрыть/i.test(t))).toBe(true)
    const f = texts(failedScreen({ ...initialState(), retryId: null }))
    expect(f.some((t) => /Double tap|Двойной тап/.test(t))).toBe(true)
  })
  it('#9: без счётчика в шапке стоят часы, даже при noClock', () => {
    const p = messagePage({ head: 'x', nowMs: 0, noClock: true }, { title: 't' })
    expect(p.containers.some((c) => c.name === 'time')).toBe(true)
    const q = messagePage({ head: 'x', nowMs: 0, noClock: true, pos: '1/2' }, { title: 't' })
    expect(q.containers.some((c) => c.name === 'pos')).toBe(true)
  })
})
