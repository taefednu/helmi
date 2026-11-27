import { copy } from '../../copy'
import { TONE, COL, heroImage, heroLabel, join, type PageSpec } from './page'

/** S21 (glasses-ux-v3, characters.md §4): дневной лимит. Почтальон спит (128×128 слева, тусклый), фразы справа. */
export function restingScreen(): PageSpec {
  return {
    menu: false,
    images: [heroImage('postman', 'sleep', 'dim')],
    containers: [
      {
        ...COL,
        id: 1,
        name: 'main',
        y: 36,
        h: 200,
        content: join(copy.resting.now, copy.resting.limit, copy.resting.bot),
        capture: true,
        brightness: TONE.body,
        padding: 1,
      },
      heroLabel(copy.characters.postman),
    ],
  }
}
