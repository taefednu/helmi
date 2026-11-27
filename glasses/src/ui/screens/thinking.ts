import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { iconOf, nameOf } from './agent'
import { TONE, join, mainPage, rule, type PageSpec } from './page'

const STEPS_SHOWN = 3

/** S9: у агента — шапка с иконкой, строка «● Готовлю …» (4) и шаги (3); без агента — один `main`. */
export function thinkingScreen(s: AppState): PageSpec {
  const lines = [
    ...s.steps.slice(-STEPS_SHOWN).map(copy.thinking.step),
    s.slow && copy.thinking.still,
  ]
  if (s.actingItem === null) return mainPage(join(copy.thinking.title, ...lines))
  const steps = join(...lines)
  const what = s.items.find((i) => i.id === s.actingItem)?.title ?? nameOf(s)
  const box = { x: 0, w: 576, padding: 4, capture: false } as const
  return {
    menu: false,
    images: [{ id: 1, name: 'icon', x: 4, y: 8, w: 20, h: 20, icon: iconOf(s), tone: 'dim' }],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        x: 28,
        w: 548,
        y: 0,
        h: 36,
        content: nameOf(s),
        brightness: TONE.head,
      },
      rule(5, 36),
      {
        ...box,
        id: 3,
        name: 'work',
        y: 66,
        h: 36,
        content: copy.thinking.working(what),
        brightness: TONE.body,
      },
      {
        ...box,
        id: 4,
        name: 'steps',
        y: 80,
        h: 168,
        content: steps,
        capture: true,
        brightness: TONE.draft,
      },
    ],
  }
}
