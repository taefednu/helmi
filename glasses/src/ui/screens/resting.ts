import { copy } from '../../copy'
import { CANVAS, join, type PageSpec } from './page'

const PIC = 96

/** S21 (glasses-ux-v3, characters.md §4): дневной лимит. Почтальон спит (96×96, тусклый) над текстом. */
export function restingScreen(): PageSpec {
  return {
    menu: false,
    images: [
      {
        id: 2,
        name: 'pic',
        x: (CANVAS.w - PIC) / 2,
        y: 24,
        w: PIC,
        h: PIC,
        character: { name: 'postman', frame: 'sleep', size: PIC },
        tone: 'dim',
      },
    ],
    containers: [
      {
        id: 1,
        name: 'main',
        x: 0,
        y: 128,
        w: CANVAS.w,
        h: 160,
        content: join(copy.resting.now, copy.resting.limit, copy.resting.bot),
        capture: true,
        brightness: 4,
        padding: 8,
      },
    ],
  }
}
