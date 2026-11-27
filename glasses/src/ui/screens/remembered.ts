import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import type { PageSpec } from './page'

/** S12: тост по центру в рамке — ««имя» запомнил» (2) и фраза агента (4). Строка ≈ 27 px: при padding 8 в 40-px контейнере симулятор рисует полосу прокрутки. */
export function rememberedScreen(s: AppState): PageSpec {
  const r = s.remembered
  const box = { w: 448, capture: false, padding: 1 } as const
  return {
    menu: false,
    containers: [
      {
        id: 1,
        name: 'frame',
        x: 48,
        y: 76,
        w: 480,
        h: 136,
        content: '',
        capture: true,
        brightness: 2,
        padding: 8,
        borderWidth: 2,
        borderRadius: 8,
      },
      {
        ...box,
        id: 2,
        name: 'what',
        x: 64,
        y: 96,
        h: 40,
        content: r?.handoff ? copy.handoff.title : copy.remembered.title(r?.name ?? ''),
        brightness: 2,
      },
      {
        ...box,
        id: 3,
        name: 'phrase',
        x: 64,
        y: 140,
        h: 56,
        content: copy.remembered.what(r?.text ?? ''),
        brightness: 4,
      },
    ],
  }
}
