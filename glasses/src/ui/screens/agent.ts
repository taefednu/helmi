import type { Item } from '../../api/types'
import { copy } from '../../copy'
import { agentItems, displayModeOf, type AppState } from '../../state/machine'
import { ICON_NAMES, type IconName } from '../icons'
import { join, type ContainerSpec, type PageSpec } from './page'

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

export function nameOf(s: AppState): string {
  return nameFor(s, s.agentId)
}

/** Яркость строки дела: 4 — нужен ты, 3 — в работе/ждём, 2 — сделано (glasses-ux-v2 §2.6). */
export const brightnessOf = (state: Item['state']): number =>
  state === 'needs_you' || state === 'failed' ? 4 : state === 'done' ? 2 : 3

/** Первое показанное дело: курсор сидит внизу окна, когда список прокручен. */
export const windowStart = (index: number, total: number, size: number = ITEMS_ON_SCREEN): number =>
  Math.max(0, Math.min(index - (size - 1), total - size))

/** S6: универсальный экран агента, один для любого агента из Item[]. */
export function agentScreen(s: AppState): PageSpec {
  const all = agentItems(s)
  const compact = displayModeOf(s) === 'compact'
  const size = compact ? COMPACT_ON_SCREEN : ITEMS_ON_SCREEN
  const rowH = compact ? 40 : 64
  const start = windowStart(s.itemIndex, all.length, size)
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const hidden = s.agentId === 'inbox' ? (s.status.hidden_today ?? 0) : 0
  const rows: ContainerSpec[] = Array.from({ length: size }, (_, k) => {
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
      brightness: item ? brightnessOf(item.state) : 3,
    }
  })
  return {
    menu: false,
    images: [{ id: 1, name: 'icon', x: 4, y: 8, w: 20, h: 20, icon: iconOf(s), tone: 'dim' }],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        x: 28,
        y: 0,
        w: 440,
        h: 36,
        content: nameOf(s),
        brightness: 2,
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
        brightness: 1,
      },
      ...rows,
      {
        ...box,
        id: 4 + size,
        name: 'hint',
        y: 252,
        h: 36,
        content: all.length === 0 ? copy.agent.hint.back : copy.agent.hint.list,
        capture: true,
        brightness: 1,
      },
    ],
  }
}
