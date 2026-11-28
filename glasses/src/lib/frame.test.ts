import { afterEach, describe, expect, it } from 'vitest'
import { copy, setLang } from '../copy'
import { FRAME, FRAME_BOTTOM, layoutFrame, type FrameModel, type Measure } from './frame'

// Подстановка измерителя: ширина буквы = 0.5 кегля (жирный шире), канвы нет.
const measure: Measure = (s, px, bold) => s.length * px * (bold ? 0.6 : 0.5)

const model = (over: Partial<FrameModel> = {}): FrameModel => ({
  head: 'NEW AGENT · “SELLER”',
  title: 'Got it',
  bullet: '•',
  bullets: ['Telegram chats, new messages', 'Drafts replies to clients ~', 'Calls you at once ~'],
  trial: { n: '4', caption: 'of last 20 — would act' },
  name: 'Seller',
  char: { ref: { name: 'seller', frame: 'idle', size: 96 } },
  ...over,
})

const LONG = 'слово '.repeat(18).trim()

afterEach(() => setLang('en'))

describe('layoutFrame', () => {
  it('reads top to bottom in the text column and keeps the bottom black', () => {
    const noTrial = model()
    delete noTrial.trial
    for (const m of [
      model(),
      model({ bullets: [LONG, LONG, LONG] }),
      { ...noTrial, reason: LONG },
      model({ name: LONG }),
    ]) {
      const ops = layoutFrame(m, measure)
      for (const t of ops) {
        expect(t.y + t.px, t.text).toBeLessThanOrEqual(FRAME_BOTTOM)
        expect(t.x + measure(t.text, t.px, t.bold), t.text).toBeLessThanOrEqual(FRAME.w)
      }
      const column = ops.filter((t) => t.x >= 160)
      expect(column.map((t) => t.y)).toEqual([...column.map((t) => t.y)].sort((a, b) => a - b))
      expect(column[0]?.px).toBeGreaterThanOrEqual(18)
      expect(column[1]).toMatchObject({ text: 'Got it', px: 24, bold: true })
    }
  })

  it('the trial digit is big and bold, the label sits to its right', () => {
    const ops = layoutFrame(model(), measure)
    expect(ops.find((t) => t.text === '4')).toMatchObject({ px: 48, bold: true, x: 160 })
    expect(ops.find((t) => t.text === 'of last 20 — would act')?.x).toBeGreaterThan(170)
  })

  it('no empty band between the digit and the menu: the digit block is centred in the free strip', () => {
    const ops = layoutFrame(model(), measure)
    const digit = ops.find((t) => t.text === '4')
    const lastBullet = Math.max(
      ...ops.filter((t) => t.x >= 160 && t.y < (digit?.y ?? 0)).map((t) => t.y + t.px),
    )
    const below = FRAME_BOTTOM - ((digit?.y ?? 0) + 48)
    const above = (digit?.y ?? 0) - lastBullet
    expect(below).toBeLessThanOrEqual(24)
    expect(Math.abs(above - below)).toBeLessThanOrEqual(10)
  })

  it('the name sits left of the text column, dim', () => {
    const name = layoutFrame(model(), measure).find((t) => t.text === 'Seller')
    expect(name?.x).toBeLessThan(150)
    expect(name?.tone).toBe('dim')
  })

  it.each(['en', 'ru'] as const)('%s: copy strings of the frame fit', (lang) => {
    setLang(lang)
    const c = copy.newAgent
    const ops = layoutFrame(
      model({
        head: c.header('Seller'),
        title: c.gotIt,
        trial: { n: '4', caption: c.trialOf(20) },
      }),
      measure,
    )
    for (const t of ops) expect(t.x + measure(t.text, t.px, t.bold)).toBeLessThanOrEqual(FRAME.w)
  })
})
