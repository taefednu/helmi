import { UNDO_RESERVE_MS } from '../../config'
import { copy } from '../../copy'
import { currentCard, type AppState } from '../../state/machine'
import { cardPreview, recipientOf } from './card'
import { join, mainPage, type PageSpec } from './page'

/** Окно отмены: кому, что именно уйдёт и сколько секунд осталось. */
export function sendingScreen(s: AppState): PageSpec {
  const card = currentCard(s)
  const to = card ? recipientOf(card) : null
  const left = s.undoLeftMs
  return mainPage(
    join(
      to !== null && copy.sending.to(to),
      card ? cardPreview(card) : '',
      '',
      s.undoing
        ? copy.sending.undoing
        : left !== null && left > UNDO_RESERVE_MS
          ? copy.sending.countdown(Math.ceil(left / 1000))
          : copy.sending.now,
    ),
  )
}
