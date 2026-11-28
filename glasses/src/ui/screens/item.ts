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
import { heroLabelOf, heroOf, nameFor, nameOf } from './agent'
import { overflows } from '../fit'
import { CARD_BIG, bigTextSupported, boldWidth, fitRows } from '../../lib/bigtext'
import { fitPx } from '../../lib/budget'
import { CARD_LINE, wrapLines } from '../reply'
import { COLS, GRID, foot, heroPage, messagePage, type Block } from './layout'
import { SPACE, TONE, heroImage, menuRow, type ContainerSpec, type PageSpec } from './page'

/** Меньше этой ширины правее выбранного пункта «остальные» не показываем. */
const REST_MIN = 60

/** Явные переносы по словам: контейнер режет по ширине сам и рвёт «16:00» посередине. */
const wrap = (text: string, px?: number): string =>
  wrapLines(text, px)
    .map((l) => l.trimEnd())
    .join('\n')

/** S14: суфлёр — длинный текст дела по одному куску, свайп листает. Только текст: картинок нет, свайп без пересборки. */
function prompterScreen(s: AppState): PageSpec {
  const item = currentItem(s)
  const chunks = promptChunks(s)
  const at = Math.min(s.chunk, chunks.length - 1)
  return messagePage(
    {
      head: item
        ? copy.agent.prompter.head(
            copy.agent.itemHeader(nameOf(s), item.with),
            at + 1,
            chunks.length,
          )
        : '',
      nowMs: s.nowMs,
    },
    {
      lines: wrap((chunks[at] ?? '').trimEnd(), COLS.full.w - 2 * GRID.pad),
      hint: copy.agent.prompter.hint(at >= chunks.length - 1),
    },
  )
}

/** Строк мелкой детали под сутью дела. */
const DETAIL_LINES = 2

/** Суть дела — первое предложение (без точки в конце), деталь — остальное; одно предложение — деталью служит `fallback`. */
function splitGist(src: string, fallback: string): { gist: string; detail: string } {
  const m = /^(.+?[.!?])(?:\s+(.*))?$/s.exec(src.trim())
  const gist = (m?.[1] ?? src).replace(/\.$/, '')
  return { gist, detail: m?.[2] || fallback }
}

/** Деталь в ≤ DETAIL_LINES строк колонки; хвост режется «…». */
function detailText(text: string): string {
  const rows = wrapLines(text, CARD_LINE).map((l) => l.trimEnd())
  if (rows.length <= DETAIL_LINES) return rows.join('\n')
  return [
    ...rows.slice(0, DETAIL_LINES - 1),
    fitPx(rows.slice(DETAIL_LINES - 1).join('\n'), CARD_LINE),
  ].join('\n')
}

/** Вопрос агента: до ASK_LINES строк колонки, хвост режется «…». */
const ASK_LINES = 2
function askText(text: string): string {
  const rows = wrapLines(text, CARD_LINE).map((l) => l.trimEnd())
  if (rows.length <= ASK_LINES) return rows.join('\n')
  return [
    ...rows.slice(0, ASK_LINES - 1),
    fitPx(rows.slice(ASK_LINES - 1).join('\n'), CARD_LINE),
  ].join('\n')
}

/** Подпись пункта меню дела. */
function itemLabel(act: ItemAct, item: Item | undefined): string {
  if (act === 'say') return copy.card.act.edit
  if (act === 'back') return copy.card.act.back
  if (item?.state === 'done') return copy.agent.did.receipt
  if (item?.act !== undefined) return copy.agent.act(item.act)
  return item?.ask !== undefined ? copy.agent.did.act : copy.agent.did.note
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
  const rowAt = (gap?: string): ContainerSpec[] =>
    menuRow(labels, itemAtOf(s), GRID.foot.y, COLS.full.x, COLS.full.x + COLS.full.w, gap)
  // Широкий зазор между пунктами (как на эталоне), если все помещаются в строку; иначе обычный.
  const wide = rowAt(copy.card.gapWide)
  const row = (wide.some(overflows) ? rowAt() : wide).filter(
    (c) => c.name !== 'rest' || (c.w >= REST_MIN && !overflows(c)),
  )
  // Тап по действию был, а сделать нечего (нет карточки или действия на сервере): подсказка занимает место меню.
  const menu = s.acted ? [{ ...foot(copy.agent.hint.unavailable, true), name: 'rest' }] : row
  // F23: у дела по цепочке над «сейчас» строка «Входящие → Поручения».
  const chain =
    item?.handed_from_agent !== undefined
      ? copy.agent.chain(nameFor(s, item.handed_from_agent), nameOf(s), item.chain_step ?? 2)
      : ''
  const was = item?.was ?? ''
  const nowSrc = item ? (done ? copy.agent.nowDone(item.now) : item.now) : ''
  const chainBlock: Block[] =
    chain !== ''
      ? [{ name: 'chain', content: chain, tone: TONE.hint, glyph: 'handoff' as const }]
      : []
  // v4 (refs/v4/item.png): суть дела крупно-жирно одной строкой картинкой, деталь мелким. Без canvas — прежний вид.
  const src = item?.now || was
  const whole = (t: string): boolean =>
    !fitRows(t, CARD_LINE, CARD_BIG.px, CARD_BIG.minPx, 1, boldWidth).cut
  let { gist, detail } = splitGist(src, item?.now ? was : '')
  // Не получилось отправить: заголовок короткий, причина (после двоеточия) — деталью.
  // Иначе, если предложение не влезло в строку: суть — до первой запятой, остаток (с заглавной) — деталью.
  const colon = item?.state === 'failed' ? /:\s+/.exec(gist) : null
  const comma = colon ?? /,\s+/.exec(gist)
  // Две строки кегля minPx (картинка 2 строки сетки = 54 px вмещает их): решающая деталь, например время, не теряется.
  let twoLines = false
  if (comma && (colon || (!whole(gist) && whole(gist.slice(0, comma.index))))) {
    const tail = src.slice(comma.index + comma[0].length)
    detail = (tail[0] ?? '').toUpperCase() + tail.slice(1)
    gist = gist.slice(0, comma.index)
  } else if (!whole(gist)) {
    if (!fitRows(gist, CARD_LINE, CARD_BIG.minPx, CARD_BIG.minPx, 2, boldWidth).cut) twoLines = true
    else {
      // Нет запятой, где можно разрезать: картинка покажет начало с «…», деталь продолжает с того же слова.
      const seen =
        fitRows(gist, CARD_LINE, CARD_BIG.px, CARD_BIG.minPx, 1, boldWidth).rows[0] ?? ''
      const rest = src
        .split(/\s+/)
        .join(SPACE)
        .slice(seen.length - 1)
        .trim()
      detail = rest === '' ? detail : (rest[0] ?? '').toUpperCase() + rest.slice(1)
    }
  }
  // Вопрос агента — последними строками тела, только если меню не называет действие сам (нет `act`): иначе вопрос
  // дублирует пункт и режется на длинном. Контейнеров не прибавляем: их потолок 8. У сделанного дела вопроса нет.
  const askRows =
    item?.ask !== undefined && item.act === undefined && !done ? askText(item.ask).split('\n') : []
  const withAsk = (text: string): string => [text, ...askRows].join('\n')
  const blocks: Block[] = bigTextSupported()
    ? [
        ...chainBlock,
        ...(gist !== ''
          ? [
              {
                name: 'msg',
                content: gist,
                tone: TONE.body,
                // Две строки с цепочкой над ними: картинка короче на поле (8 px), ей нужна третья строка сетки.
                rows: twoLines && chain !== '' ? 3 : 2,
                big: twoLines
                  ? { px: CARD_BIG.minPx, minPx: CARD_BIG.minPx, maxLines: 2 }
                  : { ...CARD_BIG, maxLines: 1 },
              },
            ]
          : []),
        ...(detail !== ''
          ? [
              {
                name: 'detail',
                content: withAsk(detailText(detail)),
                tone: done ? TONE.dim : TONE.draft,
              },
            ]
          : []),
      ]
    : [
        ...chainBlock,
        // Заметка агента лежит в `was` и это единственный текст экрана: яркость `now` (3), а не «было» (2).
        ...(was !== ''
          ? [{ name: 'was', content: was, tone: item && isNote(item) ? TONE.draft : TONE.dim }]
          : []),
        ...(nowSrc !== ''
          ? [{ name: 'now', content: withAsk(nowSrc), tone: done ? TONE.dim : TONE.draft }]
          : []),
      ]
  const hero = heroOf(s)
  return heroPage(
    {
      head: item ? copy.agent.itemHeader(nameOf(s), item.with) : '',
      nowMs: s.nowMs,
      hero: { image: heroImage(hero), label: heroLabelOf(s) },
    },
    { blocks, menu },
  )
}
