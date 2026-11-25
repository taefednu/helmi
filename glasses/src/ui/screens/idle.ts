import { waitingCount, type AppState } from '../../state/machine'
import { copy } from '../../copy'
import { join, type PageSpec } from './page'

export function idleScreen(s: AppState): PageSpec {
  const waiting = waitingCount(s)
  const { integrations, done_today, agent } = s.status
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
        content: copy.idle.header(agent === 'paused'),
        capture: false,
        brightness: 3,
        padding: 4,
      },
      {
        id: 2,
        name: 'main',
        x: 0,
        y: 56,
        w: 576,
        h: 168,
        content: join(
          copy.idle.waiting(waiting),
          '',
          waiting > 0 && copy.idle.tapToReview,
          copy.idle.holdToCommand,
        ),
        capture: true,
        brightness: 4,
        padding: 4,
      },
      {
        id: 3,
        name: 'ftr',
        x: 0,
        y: 248,
        w: 576,
        h: 40,
        content: copy.idle.footer(
          done_today,
          integrations.telegram === 'ok',
          integrations.calendar === 'ok',
        ),
        capture: false,
        brightness: 2,
        padding: 4,
      },
    ],
  }
}
