import { copy } from '../../copy'
import {
  currentItem,
  displayModeOf,
  isNote,
  promptChunks,
  type AppState,
} from '../../state/machine'
import { iconOf, nameFor, nameOf } from './agent'
import { wrapLines } from '../reply'
import type { PageSpec } from './page'

/** Явные переносы по словам: контейнер режет по ширине сам и рвёт «16:00» посередине. */
const wrap = (text: string): string =>
  wrapLines(text)
    .map((l) => l.trimEnd())
    .join('\n')

/** S14: суфлёр — длинный текст дела по одному куску, свайп листает. */
function prompterScreen(s: AppState): PageSpec {
  const item = currentItem(s)
  const chunks = promptChunks(s)
  const at = Math.min(s.chunk, chunks.length - 1)
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  return {
    menu: false,
    images: [{ id: 1, name: 'icon', x: 4, y: 8, w: 20, h: 20, icon: iconOf(s), tone: 'dim' }],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        x: 28,
        w: 440,
        y: 0,
        h: 36,
        content: item ? copy.agent.itemHeader(nameOf(s), item.with) : '',
        brightness: 2,
      },
      {
        ...box,
        id: 3,
        name: 'pos',
        x: 472,
        w: 104,
        y: 0,
        h: 36,
        content: copy.agent.prompter.pos(at + 1, chunks.length),
        brightness: 1,
      },
      // ≤ 7 строк по ~29 px
      {
        ...box,
        id: 4,
        name: 'body',
        y: 40,
        h: 208,
        content: wrap((chunks[at] ?? '').trimEnd()),
        brightness: 4,
      },
      {
        ...box,
        id: 5,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.agent.prompter.hint(at >= chunks.length - 1),
        capture: true,
        brightness: 1,
      },
    ],
  }
}

/** S7: экран дела — было (тускло), сейчас, действие ▶ (ярко). */
export function itemScreen(s: AppState): PageSpec {
  if (displayModeOf(s) === 'prompter') return prompterScreen(s)
  const item = currentItem(s)
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const done = item?.state === 'done'
  // Действие: вопрос агента (needs_you, waiting, failed) или чек у сделанного; у «в работе» действия нет.
  const act = !item
    ? ''
    : done
      ? item.receipt_id !== undefined
        ? copy.agent.receipt
        : ''
      : item.ask !== undefined
        ? copy.agent.act(item.ask)
        : ''
  const hint = s.acted
    ? copy.agent.hint.unavailable
    : act !== '' && !done
      ? copy.agent.hint.act
      : item && isNote(item)
        ? copy.agent.hint.note
        : copy.agent.hint.back
  // F23: у дела по цепочке над «сейчас» строка «Входящие → Поручения» (ярк. 1); «было» сжимается до строки.
  const chain =
    item?.handed_from_agent !== undefined
      ? copy.agent.chain(nameFor(s, item.handed_from_agent), nameOf(s), item.chain_step ?? 2)
      : ''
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
        content: item ? copy.agent.itemHeader(nameOf(s), item.with) : '',
        brightness: 2,
      },
      ...(chain !== ''
        ? [
            {
              ...box,
              id: 7,
              name: 'chain',
              y: 76,
              h: 32,
              padding: 1,
              content: chain,
              brightness: 1,
            },
          ]
        : []),
      {
        ...box,
        id: 3,
        name: 'was',
        y: 40,
        h: chain !== '' ? 36 : 56,
        content: wrap(item?.was ?? ''),
        // Заметка агента лежит в `was` и это единственный текст экрана: яркость `now` (3), а не «было» (2).
        brightness: item && isNote(item) ? 3 : 2,
      },
      {
        ...box,
        id: 4,
        name: 'now',
        y: chain !== '' ? 108 : 96,
        h: chain !== '' ? 64 : 76,
        content: item ? wrap(done ? copy.agent.nowDone(item.now) : item.now) : '',
        brightness: done ? 2 : 3,
      },
      {
        ...box,
        id: 5,
        name: 'act',
        y: 176,
        h: 68,
        content: act,
        brightness: 4,
        ...(act !== '' && { borderWidth: 1, borderRadius: 6, padding: 8 }),
      },
      { ...box, id: 6, name: 'hint', y: 252, h: 36, content: hint, capture: true, brightness: 1 },
    ],
  }
}
