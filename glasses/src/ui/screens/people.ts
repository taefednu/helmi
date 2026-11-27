import { copy } from '../../copy'
import { peopleOf, type AppState } from '../../state/machine'
import { COMPACT_ON_SCREEN, iconOf, windowStart } from './agent'
import { TONE } from './page'
import type { ContainerSpec, PageSpec } from './page'

/** S4 (glasses-ux-v2): Входящие по людям. Раскладка как у компактного S6: шапка, до 5 отправителей по строке, подсказка. */
export function peopleScreen(s: AppState): PageSpec {
  const people = peopleOf(s)
  const at = Math.min(s.personIndex, Math.max(0, people.length - 1))
  const start = windowStart(at, people.length, COMPACT_ON_SCREEN)
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const rows: ContainerSpec[] = Array.from({ length: COMPACT_ON_SCREEN }, (_, k) => {
    const p = people[start + k]
    return {
      ...box,
      id: 4 + k,
      name: 'who' + (k + 1),
      y: 40 + 40 * k,
      h: 40,
      content: p
        ? copy.people.row(start + k === at, p.from, p.gist)
        : people.length === 0 && k === 0
          ? copy.agent.empty
          : '',
      brightness: TONE.body,
    }
  })
  return {
    menu: true,
    images: [{ id: 1, name: 'icon', x: 4, y: 8, w: 20, h: 20, icon: iconOf(s), tone: 'dim' }],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        x: 28,
        y: 0,
        w: 440,
        h: 36,
        content: copy.people.title,
        brightness: TONE.head,
      },
      {
        ...box,
        id: 3,
        name: 'time',
        x: 472,
        y: 0,
        w: 104,
        h: 36,
        content: copy.idle.clock(new Date(s.nowMs)),
        brightness: TONE.hint,
      },
      ...rows,
      {
        ...box,
        id: 4 + COMPACT_ON_SCREEN,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.people.hint,
        capture: true,
        brightness: TONE.hint,
      },
    ],
  }
}
