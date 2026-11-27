import type { Item } from '../../api/types'
import { copy } from '../../copy'
import { bigTextSupported } from '../../lib/bigtext'
import { agentItems, displayModeOf, type AppState } from '../../state/machine'
import { ICON_NAMES, type IconName } from '../icons'
import { characterOf } from '../characters'
import { heroPage, type Block } from './layout'
import {
  TONE,
  COL,
  bigText,
  heroImage,
  heroLabel,
  join,
  type ContainerSpec,
  type PageSpec,
} from './page'

/** Дел на экране: 2 строки каждое, 3 дела = 192 px (glasses-ux-v2 §3 S6). */
export const ITEMS_ON_SCREEN = 3
/** Вид `compact`: одна строка на дело, 5 дел = 200 px (F14). */
export const COMPACT_ON_SCREEN = 5

/** Иконка агента: плитка с сервера, иначе по id; чужие (кастомные) агенты — generic. */
export const iconOf = (s: AppState): IconName =>
  s.agents.find((a) => a.id === s.agentId)?.icon_key ??
  ICON_NAMES.find((n) => n === s.agentId) ??
  'generic'

/** Имя агента для шапки: плитка с сервера (на языке пользователя), иначе словарь. */
export function nameFor(s: AppState, id: string | null): string {
  const names: Record<string, string> = copy.agent.names
  return (
    s.agents.find((a) => a.id === id)?.name ??
    (id !== null ? names[id] : undefined) ??
    copy.agent.names.generic
  )
}

/**
 * Персонаж агента экрана: у своих агентов — их герой, Входящие — Почтальон, Поручения — Переговорщик.
 * У карточки — по её `agent_id`, а не по открытому агенту.
 */
export function heroOf(s: AppState, card?: { agent_id?: string }) {
  const agent = (card ? (card.agent_id ?? 'inbox') : s.agentId) ?? 'inbox'
  return characterOf(s.agents.find((a) => a.id === agent) ?? { id: agent, icon_key: 'generic' })
}

export function nameOf(s: AppState): string {
  return nameFor(s, s.agentId)
}

/** Яркость строки дела: 4 — нужен ты, 3 — в работе/ждём, 2 — сделано (glasses-ux-v2 §2.6). */
export const brightnessOf = (state: Item['state']): number =>
  state === 'needs_you' || state === 'failed' ? TONE.body : state === 'done' ? TONE.dim : TONE.draft

/** Первое показанное дело: курсор сидит внизу окна, когда список прокручен. */
export const windowStart = (index: number, total: number, size: number = ITEMS_ON_SCREEN): number =>
  Math.max(0, Math.min(index - (size - 1), total - size))

/** S6' пустой список (шаблон A): «Всё сделано» тусклее, «Скрыл N» крупно картинкой в колонке, подсказка 1. */
function emptyScreen(s: AppState): PageSpec {
  const hidden = s.agentId === 'inbox' ? (s.status.hidden_today ?? 0) : 0
  const hero = heroOf(s)
  // Число крупно двумя тайлами колонки (canvas) или то же предложением текстом; нет скрытых — блока нет.
  const stat: Block[] =
    hidden <= 0
      ? []
      : bigTextSupported()
        ? [
            {
              name: 'hidden',
              content: String(hidden),
              tone: TONE.body,
              rows: 4,
              big: {
                px: 56,
                minPx: 56,
                maxLines: 1,
                stat: { caption: copy.agent.hiddenCaption, sub: copy.agent.hiddenSub },
              },
            },
          ]
        : [{ name: 'hidden', content: copy.agent.hiddenToday(hidden), tone: TONE.dim, rows: 2 }]
  return heroPage(
    {
      head: nameOf(s),
      nowMs: s.nowMs,
      hero: { image: heroImage(hero), label: copy.characters[hero] },
    },
    {
      blocks: [...stat, { name: 'item1', content: copy.agent.empty, tone: TONE.body, rows: 1 }],
      hint: copy.agent.hint.back,
    },
  )
}

/** S6: универсальный экран агента, один для любого агента из Item[]. */
export function agentScreen(s: AppState): PageSpec {
  const all = agentItems(s)
  if (all.length === 0) return emptyScreen(s)
  const compact = displayModeOf(s) === 'compact'
  const size = compact ? COMPACT_ON_SCREEN : ITEMS_ON_SCREEN
  const rowH = compact ? 40 : 64
  const start = windowStart(s.itemIndex, all.length, size)
  // Персонаж 128×128 слева (x=12, y=12), имя под ним; весь текст в колонке справа (x ≥ 156), как на остальных экранах.
  const box = { ...COL, capture: false, padding: 4 } as const
  const hidden = s.agentId === 'inbox' ? (s.status.hidden_today ?? 0) : 0
  const allRows: ContainerSpec[] = Array.from({ length: size }, (_, k) => {
    const item = all[start + k]
    const empty = all.length === 0 && k === 0
    const first = copy.agent.row(
      start + k === s.itemIndex,
      item ? copy.agent.glyph[item.state] : '',
      item?.title ?? '',
    )
    return {
      ...box,
      id: 4 + k,
      name: 'item' + (k + 1),
      y: 40 + rowH * k,
      h: rowH,
      content: item
        ? compact
          ? first
          : join(first, copy.agent.rowLine(item.line))
        : empty
          ? copy.agent.empty
          : // F2-11: пустой список Входящих — вторая строка «Сегодня скрыл N…»
            hidden > 0 && all.length === 0 && k === 1
            ? copy.agent.hiddenToday(hidden)
            : '',
      brightness: item ? brightnessOf(item.state) : TONE.draft,
    }
  })
  // Пустые Входящие: «Скрыл N…» крупно картинкой 288×96 на месте второй строки (canvas); без canvas — прежний текст.
  const hiddenBig = hidden > 0 && all.length === 0 && bigTextSupported()
  const second = allRows[1]
  const big =
    hiddenBig && second
      ? bigText(
          {
            id: 31,
            name: 'hidden',
            x: COL.x,
            y: second.y,
            w: 288,
            h: 96,
            content: copy.agent.hiddenToday(hidden),
            px: 28,
          },
          'bright',
          second,
        )
      : { container: second }
  const rows = hiddenBig ? allRows.slice(0, 1) : allRows
  return {
    menu: false,
    images: [heroImage(heroOf(s)), ...('image' in big ? [big.image] : [])],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        y: 0,
        w: 304,
        h: 36,
        content: nameOf(s),
        brightness: TONE.head,
      },
      {
        ...box,
        id: 3,
        name: 'time',
        x: 472,
        y: 0,
        w: 104,
        h: 36,
        content: copy.idle.clock(new Date(s.nowMs)),
        brightness: TONE.hint,
      },
      ...rows,
      // Компактный список (5 строк) занимает все 8 контейнеров: подписи под персонажем в нём нет.
      ...(compact ? [] : [heroLabel(copy.characters[heroOf(s)])]),
      {
        ...box,
        id: 4 + size,
        name: 'hint',
        y: 252,
        h: 36,
        content: all.length === 0 ? copy.agent.hint.back : copy.agent.hint.list,
        capture: true,
        brightness: TONE.hint,
      },
    ],
  }
}
