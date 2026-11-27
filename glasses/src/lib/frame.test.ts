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
  trial: { n: '4', unit: 'times it would do it', sub: 'on your recent messages' },
  name: 'Seller',
  note: '~ my guess, edit on the phone',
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
      model({ name: LONG, note: LONG }),
    ]) {
      const ops = layoutFrame(m, measure)
      for (const t of ops) {
        expect(t.y + t.px, t.text).toBeLessThanOrEqual(FRAME_BOTTOM)
        expect(t.x + measure(t.text, t.px, t.bold), t.text).toBeLessThanOrEqual(FRAME.w)
      }
      const column = ops.filter((t) => t.x >= 150)
      expect(column.map((t) => t.y)).toEqual([...column.map((t) => t.y)].sort((a, b) => a - b))
      expect(column[0]?.px).toBe(12)
      expect(column[1]).toMatchObject({ text: 'Got it', px: 24, bold: true })
    }
  })

  it('the trial digit is big and bold, the label sits to its right', () => {
    const ops = layoutFrame(model(), measure)
    expect(ops.find((t) => t.text === '4')).toMatchObject({ px: 40, bold: true, x: 150 })
    expect(ops.find((t) => t.text === 'times it would do it')?.x).toBeGreaterThan(170)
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
        head: c.header('Seller').toUpperCase(),
        title: c.gotIt,
        trial: { n: '4', unit: c.trialUnit(4), sub: c.trialSub },
        note: c.assumedNote,
      }),
      measure,
    )
    for (const t of ops) expect(t.x + measure(t.text, t.px, t.bold)).toBeLessThanOrEqual(FRAME.w)
  })
})
