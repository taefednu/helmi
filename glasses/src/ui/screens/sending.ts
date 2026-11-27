import { UNDO_RESERVE_MS } from '../../config'
import { copy } from '../../copy'
import { currentCard, replyPageOf, type AppState } from '../../state/machine'
import { nameOf } from './agent'
import { recipientOf } from './card'
import { TONE, glyphLead } from './page'
import type { PageSpec } from './page'
import { SEND_LINES, replyPages, showPage } from '../reply'

/** Окно отмены (S5): кому, что именно уйдёт и сколько секунд осталось — каждое в своём контейнере. */
export function sendingScreen(s: AppState): PageSpec {
  const card = currentCard(s)
  const to = card ? recipientOf(card) : null
  const left = s.undoLeftMs
  // Ответ от имени юзера не режем (spec-v2 §0.3): не влезает — листается свайпом, отсчёт виден на каждой странице.
  const pages = card ? replyPages(card, SEND_LINES) : ['']
  const at = Math.min(replyPageOf(s), pages.length - 1)
  const clock = glyphLead(40, 'clock', { x: 4, y: 260 }, 'dim')
  const box = { x: 0, w: 576, padding: 1, capture: false } as const
  return {
    menu: false,
    images: clock.images,
    containers: [
      {
        ...box,
        id: 4,
        name: 'where',
        y: 0,
        h: 30,
        content: s.origin === 'item' ? nameOf(s) : copy.card.title,
        brightness: TONE.dim,
      },
      {
        ...box,
        id: 1,
        name: 'done',
        y: 30,
        h: 30,
        content:
          to === null
            ? ''
            : pages.length > 1
              ? copy.sending.toPage(to, at + 1, pages.length)
              : copy.sending.to(to),
        brightness: TONE.body,
      },
      {
        ...box,
        id: 2,
        name: 'text',
        y: 62,
        h: 184,
        padding: 4,
        content: showPage(pages[at] ?? ''),
        brightness: TONE.draft,
      },
      {
        ...box,
        id: 3,
        name: 'hint',
        x: clock.shift,
        w: 576 - clock.shift,
        y: 252,
        h: 36,
        content:
          clock.lead +
          (s.undoing
            ? copy.sending.undoing
            : left === null || left <= 0
              ? copy.sending.now
              : left > UNDO_RESERVE_MS
                ? copy.sending.countdown(Math.ceil(left / 1000))
                : copy.sending.late(Math.ceil(left / 1000))), // 5…2 с отменой, последняя секунда без (запас на сеть)
        capture: true,
        brightness: TONE.body,
      },
    ],
  }
}
