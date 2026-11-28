import { UNDO_RESERVE_MS } from '../../config'
import { copy } from '../../copy'
import { currentCard, replyPageOf, type AppState } from '../../state/machine'
import { nameOf } from './agent'
import { recipientOf } from './card'
import { messagePage } from './layout'
import { TONE, type PageSpec } from './page'
import { SEND_LINES, replyPages, showPage } from '../reply'

/** Окно отмены (S5): кому, что именно уйдёт и сколько секунд осталось — каждое в своём контейнере. */
export function sendingScreen(s: AppState): PageSpec {
  const card = currentCard(s)
  const to = card ? recipientOf(card) : null
  const left = s.undoLeftMs
  // Ответ от имени юзера не режем (spec-v2 §0.3): не влезает — листается свайпом, отсчёт виден на каждой странице.
  const pages = card ? replyPages(card, SEND_LINES) : ['']
  const at = Math.min(replyPageOf(s), pages.length - 1)
  const countdown = s.undoing
    ? copy.sending.undoing
    : left === null || left <= 0
      ? copy.sending.now
      : left > UNDO_RESERVE_MS
        ? copy.sending.countdown(Math.ceil(left / 1000))
        : copy.sending.late(Math.ceil(left / 1000)) // 5…2 с отменой, последняя секунда без (запас на сеть)
  return messagePage(
    { head: s.origin === 'item' ? nameOf(s) : copy.card.title, nowMs: s.nowMs },
    {
      title:
        to === null
          ? ''
          : s.undoing
            ? copy.sending.cancelling(to, at + 1, pages.length)
            : pages.length > 1
              ? copy.sending.toPage(to, at + 1, pages.length)
              : copy.sending.to(to),
      glyph: 'clock',
      lines: showPage(pages[at] ?? ''),
      hint: countdown,
      hintTone: s.undoing ? TONE.body : TONE.draft,
    },
  )
}
