import { copy } from '../../copy'
import type { Item } from '../../api/types'
import {
  currentItem,
  displayModeOf,
  isNote,
  itemActsOf,
  itemAtOf,
  promptChunks,
  type AppState,
  type ItemAct,
} from '../../state/machine'
import { heroOf, iconOf, nameFor, nameOf } from './agent'
import { overflows } from '../fit'
import { wrapLines } from '../reply'
import { COLS, GRID, foot, heroPage, type Block } from './layout'
import { TONE, heroImage, menuRow, type PageSpec } from './page'

/** Меньше этой ширины правее выбранного пункта «остальные» не показываем. */
const REST_MIN = 60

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
        brightness: TONE.head,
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
        brightness: TONE.hint,
      },
      // ≤ 7 строк по ~29 px
      {
        ...box,
        id: 4,
        name: 'body',
        y: 40,
        h: 208,
        content: wrap((chunks[at] ?? '').trimEnd()),
        brightness: TONE.body,
      },
      {
        ...box,
        id: 5,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.agent.prompter.hint(at >= chunks.length - 1),
        capture: true,
        brightness: TONE.hint,
      },
    ],
  }
}

/** Подпись пункта меню дела. */
function itemLabel(act: ItemAct, item: Item | undefined): string {
  if (act === 'say') return copy.card.act.edit
  if (act === 'back') return copy.card.act.back
  if (item?.state === 'done') return copy.agent.did.receipt
  return item?.ask !== undefined ? copy.agent.act(item.ask) : copy.agent.did.note
}

/**
 * S7 (шаблон A): персонаж агента слева, справа шапка, цепочка (со стрелкой передачи), «было» и «сейчас»; внизу меню
 * действий в одну строку: выбранный пункт в рамке, остальные правее, если помещаются (иначе они по свайпу).
 * Пункты — из данных дела (itemActsOf); свайп выбирает, тап выполняет, двойной тап — назад.
 */
export function itemScreen(s: AppState): PageSpec {
  if (displayModeOf(s) === 'prompter') return prompterScreen(s)
  const item = currentItem(s)
  const done = item?.state === 'done'
  const labels = itemActsOf(s).map((a) => itemLabel(a, item))
  // Остальные пункты не влезли рядом с выбранным: места под них нет, листаются свайпом.
  const row = menuRow(
    labels,
    itemAtOf(s),
    GRID.foot.y,
    COLS.full.x,
    COLS.full.x + COLS.full.w,
  ).filter((c) => c.name !== 'rest' || (c.w >= REST_MIN && !overflows(c)))
  // Тап по действию был, а сделать нечего (нет карточки или действия на сервере): подсказка занимает место меню.
  const menu = s.acted ? [{ ...foot(copy.agent.hint.unavailable, true), name: 'rest' }] : row
  // F23: у дела по цепочке над «сейчас» строка «Входящие → Поручения».
  const chain =
    item?.handed_from_agent !== undefined
      ? copy.agent.chain(nameFor(s, item.handed_from_agent), nameOf(s), item.chain_step ?? 2)
      : ''
  const was = item?.was ?? ''
  const nowSrc = item ? (done ? copy.agent.nowDone(item.now) : item.now) : ''
  const blocks: Block[] = [
    ...(chain !== ''
      ? [{ name: 'chain', content: chain, tone: TONE.hint, glyph: 'handoff' as const }]
      : []),
    // Заметка агента лежит в `was` и это единственный текст экрана: яркость `now` (3), а не «было» (2).
    ...(was !== ''
      ? [{ name: 'was', content: was, tone: item && isNote(item) ? TONE.draft : TONE.dim }]
      : []),
    ...(nowSrc !== ''
      ? [{ name: 'now', content: nowSrc, tone: done ? TONE.dim : TONE.draft }]
      : []),
  ]
  const hero = heroOf(s)
  return heroPage(
    {
      head: item ? copy.agent.itemHeader(nameOf(s), item.with) : '',
      nowMs: s.nowMs,
      hero: { image: heroImage(hero), label: copy.characters[hero] },
    },
    { blocks, menu },
  )
}
