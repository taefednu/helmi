import { copy } from '../../copy'
import { TONE, COL, bigText, heroImage, heroLabel, join, type PageSpec } from './page'

/**
 * S21 (glasses-ux-v3, characters.md §4): дневной лимит. Почтальон спит (128×128 слева, тусклый), фразы справа.
 * «Лимит исчерпан» крупно картинкой 288×88 (canvas); без canvas — прежний один текстовый контейнер.
 */
export function restingScreen(): PageSpec {
  const box = { ...COL, padding: 1, capture: false } as const
  const big = bigText(
    { id: 31, name: 'limit', x: COL.x, y: 72, w: 288, h: 88, content: copy.resting.limit, px: 34 },
    'bright',
    {
      ...box,
      id: 1,
      name: 'main',
      y: 36,
      h: 200,
      content: join(copy.resting.now, copy.resting.limit, copy.resting.bot),
      capture: true,
      brightness: TONE.body,
    },
  )
  if ('container' in big)
    return {
      menu: false,
      images: [heroImage('postman', 'sleep', 'dim')],
      containers: [big.container, heroLabel(copy.characters.postman)],
    }
  return {
    menu: false,
    images: [heroImage('postman', 'sleep', 'dim'), big.image],
    containers: [
      {
        ...box,
        id: 1,
        name: 'now',
        y: 36,
        h: 30,
        content: copy.resting.now,
        brightness: TONE.body,
      },
      {
        ...box,
        id: 2,
        name: 'bot',
        y: 166,
        h: 60,
        content: copy.resting.bot,
        capture: true,
        brightness: TONE.draft,
      },
      heroLabel(copy.characters.postman),
    ],
  }
}
