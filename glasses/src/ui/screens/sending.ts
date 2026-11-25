import { UNDO_RESERVE_MS } from '../../config'
import { copy } from '../../copy'
import { currentCard, type AppState } from '../../state/machine'
import { cardPreview, recipientOf } from './card'
import type { PageSpec } from './page'
import { wrapLines } from '../reply'

/** Строк ответа, что влезают в контейнер `text` (≈ 27 px на строку). */
const TEXT_LINES = 7

/**
 * Текст ответа: влезает — целиком, иначе первые строки и «… ещё N строк». Единственное место, где ответ
 * режется (glasses-ux-v2 S5): пользователь уже прочёл его целиком на S2, а адресат и отсчёт обязаны
 * оставаться на экране (и страница — под лимитом ~1000 символов на rebuild, even-hub-notes).
 */
function cut(text: string): string {
  const all = wrapLines(text).map((l) => l.trimEnd())
  if (all.length <= TEXT_LINES) return all.join('\n')
  const keep = TEXT_LINES - 1
  return [...all.slice(0, keep), copy.card.moreLines(all.length - keep)].join('\n')
}

/** Окно отмены (S5): кому, что именно уйдёт и сколько секунд осталось — каждое в своём контейнере. */
export function sendingScreen(s: AppState): PageSpec {
  const card = currentCard(s)
  const to = card ? recipientOf(card) : null
  const left = s.undoLeftMs
  const box = { x: 0, w: 576, padding: 1, capture: false } as const
  return {
    menu: false,
    containers: [
      {
        ...box,
        id: 1,
        name: 'done',
        y: 0,
        h: 30,
        content: to !== null ? copy.sending.to(to) : '',
        brightness: 4,
      },
      {
        ...box,
        id: 2,
        name: 'text',
        y: 32,
        h: 214,
        content: card ? cut(cardPreview(card)) : '',
        brightness: 3,
      },
      {
        ...box,
        id: 3,
        name: 'hint',
        y: 252,
        h: 36,
        content: s.undoing
          ? copy.sending.undoing
          : left !== null && left > UNDO_RESERVE_MS
            ? copy.sending.countdown(Math.ceil(left / 1000))
            : copy.sending.now,
        capture: true,
        brightness: 4,
      },
    ],
  }
}
