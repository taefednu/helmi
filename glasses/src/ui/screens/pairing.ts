import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { TONE, CANVAS, join, type PageSpec } from './page'

/** S20 (glasses-ux-v3): просьба сверху, код отдельным контейнером с пустыми строками вокруг и максимальной яркостью. */
export function pairingScreen(s: AppState): PageSpec {
  const { code } = s.pairing
  const box = { x: 0, w: CANVAS.w, padding: 8 } as const
  // INV-10d: до сопряжения — просьба и код, больше ничего (адрес не показываем).
  return {
    menu: false,
    containers: [
      {
        ...box,
        id: 1,
        name: 'ask',
        y: 40,
        h: 80,
        content: copy.pairing.ask,
        capture: false,
        brightness: TONE.draft,
      },
      {
        ...box,
        id: 2,
        name: 'code',
        y: 124,
        h: 124,
        content: join('', code === null ? copy.pairing.waiting : copy.pairing.code(code), ''),
        capture: true,
        brightness: TONE.body,
      },
    ],
  }
}
