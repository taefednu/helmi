import { copy } from '../../copy'
import type { Item } from '../../api/types'
import { fitPx } from '../../lib/budget'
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
import { CARD_LINE, wrapLines } from '../reply'
import {
  TONE,
  COL,
  heroImage,
  glyphLead,
  heroLabel,
  menuStack,
  type ContainerSpec,
  type PageSpec,
} from './page'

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

/** Не больше n строк колонки; лишнее — «…» в конце последней. */
function clip(text: string, n: number): string {
  const l = wrapLines(text, CARD_LINE)
  if (l.length <= n) return l.map((x) => x.trimEnd()).join('\n')
  const head = l.slice(0, n - 1).map((x) => x.trimEnd())
  return [...head, fitPx(l.slice(n - 1).join(''), CARD_LINE)].join('\n')
}

/** Высота контейнера на n строк (≈ 27 px на строку + padding). */
const heightOf = (text: string): number => 27 * Math.max(1, text.split('\n').length) + 3

/** Подпись пункта меню дела. */
function itemLabel(act: ItemAct, item: Item | undefined): string {
  if (act === 'say') return copy.card.act.edit
  if (act === 'back') return copy.card.act.back
  if (item?.state === 'done') return copy.agent.did.receipt
  return item?.ask !== undefined ? copy.agent.act(item.ask) : copy.agent.did.note
}

/**
 * S7 (glasses-ux-v3): персонаж агента слева, справа шапка, цепочка, «было» (тускло) и «сейчас», внизу меню
 * столбиком: выбранный пункт в рамке («Да, предложи 16:30»), под ним тусклые «Сказать иначе» и «Назад».
 * Пункты — из данных дела (itemActsOf); свайп выбирает, тап выполняет, двойной тап — назад.
 */
export function itemScreen(s: AppState): PageSpec {
  if (displayModeOf(s) === 'prompter') return prompterScreen(s)
  const item = currentItem(s)
  const done = item?.state === 'done'
  const box = { ...COL, capture: false, padding: 1 } as const
  const labels = itemActsOf(s).map((a) => itemLabel(a, item))
  const menu = menuStack(labels, itemAtOf(s))
  // Вопрос действия не обрезаем «…» по бюджету: он переносится на 2 строки рамки, текст дела уступает место.
  const sel = menu.find((c) => c.name === 'sel')
  if (sel) {
    const picked = clip(sel.content, 2)
    const grow = 27 * (picked.split('\n').length - 1)
    Object.assign(sel, { content: picked, y: sel.y - grow, h: sel.h + grow })
  }
  const textEnd = sel?.y ?? 244
  // Тап по действию был, а сделать нечего (нет карточки или действия на сервере): подсказка вместо тусклых пунктов.
  if (s.acted) for (const c of menu) if (c.name === 'rest') c.content = copy.agent.hint.unavailable
  // F23: у дела по цепочке над «сейчас» строка «Входящие → Поручения» (ярк. 1).
  const chain =
    item?.handed_from_agent !== undefined
      ? copy.agent.chain(nameFor(s, item.handed_from_agent), nameOf(s), item.chain_step ?? 2)
      : ''
  const was = clip(item?.was ?? '', chain !== '' ? 1 : 2)
  // «Сейчас» до 3 строк, но блоки не заходят в рамку выбранного пункта.
  const nowSrc = item ? (done ? copy.agent.nowDone(item.now) : item.now) : ''
  const used = (chain !== '' ? 30 : 0) + (was !== '' ? heightOf(was) : 0)
  let nowN = 3
  while (nowN > 1 && 36 + used + 27 * nowN + 3 > textEnd) nowN--
  const now = clip(nowSrc, nowN)
  // Стрелка передачи — картинкой слева от цепочки (≤ 2 картинок на странице).
  const arrow = glyphLead(40, 'handoff', { x: COL.x, y: 41 }, 'dim')
  const stack: [string, string, number][] = [
    ['chain', chain, TONE.hint],
    // Заметка агента лежит в `was` и это единственный текст экрана: яркость `now` (3), а не «было» (2).
    ['was', was, item && isNote(item) ? TONE.draft : TONE.dim],
    ['now', now, done ? TONE.dim : TONE.draft],
  ]
  let y = 36
  const texts: ContainerSpec[] = stack
    .filter(([, text]) => text !== '')
    .map(([name, content, brightness], k) => {
      const c = { ...box, id: 3 + k, name, y, h: heightOf(content), content, brightness }
      if (name === 'chain')
        Object.assign(c, {
          x: COL.x + arrow.shift,
          w: COL.w - arrow.shift,
          content: arrow.lead + content,
        })
      y += c.h
      return c
    })
  const hero = heroOf(s)
  return {
    menu: false,
    images: [heroImage(hero), ...(chain !== '' ? arrow.images : [])],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        y: 6,
        h: 30,
        content: item ? copy.agent.itemHeader(nameOf(s), item.with) : '',
        brightness: TONE.head,
      },
      ...texts,
      heroLabel(copy.characters[hero]),
      ...menu,
    ],
  }
}
