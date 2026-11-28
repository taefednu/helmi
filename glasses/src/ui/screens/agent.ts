import type { AgentTile, Item } from '../../api/types'
import { copy } from '../../copy'
import { bigTextSupported } from '../../lib/bigtext'
import { agentItems, displayModeOf, type AppState } from '../../state/machine'
import { ICON_NAMES, type IconName } from '../icons'
import { builtOf, characterOf } from '../characters'
import { COLS, heroPage, innerPx, type Block } from './layout'
import { TONE, heroImage, join, type ImageSpec, type PageSpec } from './page'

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

/** Плитка агента по id: с сервера, иначе по id (встроенные агенты не теряют `icon_key`, а с ним — своего героя). */
export const tileOf = (
  s: AppState,
  id: string,
): { id: string; icon_key: string; character?: string; avatar?: AgentTile['avatar'] } =>
  s.agents.find((a) => a.id === id) ?? {
    id,
    icon_key: ICON_NAMES.find((n) => n === id) ?? 'generic',
  }

/** Картинка персонажа агента экрана: собранное лицо плитки, а без него (или без сети) — герой (`heroOf`). */
export function heroImageOf(s: AppState, card?: { agent_id?: string }): ImageSpec {
  const agent = (card ? (card.agent_id ?? 'inbox') : s.agentId) ?? 'inbox'
  return heroImage(heroOf(s, card), 'idle', 'bright', builtOf(tileOf(s, agent)))
}

/**
 * Персонаж агента экрана: один на всех экранах (`characterOf`): герой агента, Входящие — Почтальон, Поручения — Переговорщик.
 * У карточки — по её `agent_id`, а не по открытому агенту.
 */
export function heroOf(s: AppState, card?: { agent_id?: string }) {
  const agent = (card ? (card.agent_id ?? 'inbox') : s.agentId) ?? 'inbox'
  return characterOf(tileOf(s, agent))
}

/** Подпись под персонажем: у встроенных агентов — имя героя, у своих — имя агента (не «Новенький»). */
export function heroLabelOf(s: AppState, card?: { agent_id?: string }): string {
  const agent = (card ? (card.agent_id ?? 'inbox') : s.agentId) ?? 'inbox'
  const own = !ICON_NAMES.some((n) => n === agent)
  return own ? nameFor(s, agent) : copy.characters[heroOf(s, card)]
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
      hero: { image: heroImageOf(s), label: heroLabelOf(s) },
    },
    {
      blocks: [...stat, { name: 'item1', content: copy.agent.empty, tone: TONE.body, rows: 1 }],
      hint: copy.agent.hint.back,
    },
  )
}

/**
 * S6 список дел (v4): шапка, персонаж слева, строки текстом в колонке x=160 на шаге 27 от y=44 (меняются на свайп,
 * поэтому не картинка). Раскладка и яркость не зависят от курсора — свайп меняет только текст (textContainerUpgrade):
 * выбранное дело отмечено ▶, а не яркостью (яркость контейнера = пересборка страницы).
 */
export function agentScreen(s: AppState): PageSpec {
  const all = agentItems(s)
  if (all.length === 0) return emptyScreen(s)
  const compact = displayModeOf(s) === 'compact'
  const size = compact ? COMPACT_ON_SCREEN : ITEMS_ON_SCREEN
  const start = windowStart(s.itemIndex, all.length, size)
  const blocks: Block[] = all.slice(start, start + size).map((item, k) => {
    const first = copy.agent.row(
      start + k === s.itemIndex,
      copy.agent.glyph[item.state],
      item.title,
      innerPx(COLS.side),
    )
    return {
      name: 'item' + (k + 1),
      content: compact ? first : join(first, copy.agent.rowLine(item.line, innerPx(COLS.side))),
      tone: TONE.draft,
      rows: compact ? 1 : 2,
    }
  })
  const page = heroPage(
    {
      head: nameOf(s),
      nowMs: s.nowMs,
      hero: { image: heroImageOf(s), label: heroLabelOf(s) },
    },
    { blocks, hint: copy.agent.hint.list },
  )
  // Компактный список (5 строк) занимает все 8 контейнеров: подписи под персонажем в нём нет.
  return compact ? { ...page, containers: page.containers.filter((c) => c.name !== 'cname') } : page
}
