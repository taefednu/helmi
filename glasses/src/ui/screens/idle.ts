import { waitingCount, type AppState } from '../../state/machine'
import { TIMERS } from '../../config'
import { copy } from '../../copy'
import { join, type PageSpec } from './page'

/**
 * Главный экран: тусклый (яркость 1–2), живёт весь день. Подсказки и статусы — только в окне
 * «peek» после тапа. Раскладка одна для обоих режимов: меняется текст, а не контейнеры, поэтому
 * переход идёт через textContainerUpgrade, без пересборки страницы и мерцания.
 * Размера шрифта нет (SDK): «крупное» время — это самая яркая строка экрана.
 */
export function idleScreen(s: AppState): PageSpec {
  const waiting = waitingCount(s)
  const { integrations, done_today, agent, incoming, incoming_from } = s.status
  const peek = s.peekMs < TIMERS.idlePeekMs
  return {
    menu: true,
    containers: [
      {
        id: 1,
        name: 'hdr',
        x: 0,
        y: 0,
        w: 576,
        h: 40,
        content: peek ? copy.idle.header(agent === 'paused', waiting) : '',
        capture: false,
        brightness: 3,
        padding: 4,
      },
      {
        id: 4,
        name: 'clock',
        x: 0,
        y: 48,
        w: 576,
        h: 56,
        content: copy.idle.clock(new Date(s.nowMs)),
        capture: false,
        brightness: 2,
        padding: 4,
      },
      // y=104..144: тихая строка серии (решение 25.11). Под «следующую встречу» данных пока нет.
      {
        id: 6,
        name: 'incoming',
        x: 0,
        y: 104,
        w: 576,
        h: 40,
        content:
          integrations.ai === 'down'
            ? copy.idle.aiDown
            : copy.idle.incoming(incoming, incoming_from),
        capture: false,
        brightness: 1,
        padding: 4,
      },
      {
        id: 2,
        name: 'main',
        x: 0,
        y: 148,
        w: 576,
        h: 56,
        content: join(copy.idle.waiting(waiting), waiting > 0 && copy.idle.tapToReview),
        capture: true,
        brightness: 1,
        padding: 4,
      },
      {
        id: 5,
        name: 'hint',
        x: 0,
        y: 208,
        w: 576,
        h: 40,
        content: peek ? copy.idle.holdToCommand : '',
        capture: false,
        brightness: 3,
        padding: 4,
      },
      {
        id: 3,
        name: 'ftr',
        x: 0,
        y: 248,
        w: 576,
        h: 40,
        content: peek
          ? copy.idle.footer(
              done_today,
              integrations.telegram === 'ok',
              integrations.calendar === 'ok',
            )
          : '',
        capture: false,
        brightness: 2,
        padding: 4,
      },
    ],
  }
}
