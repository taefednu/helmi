import { copy } from '../copy'
import type { MenuAction } from '../state/events'
import { canLook, canSplit, type AppState } from '../state/machine'

/** itemID для SDK: uint32 ≠ 0, фиксированы, чтобы события меню разбирались без состояния. */
const IDS: Record<MenuAction, number> = {
  command: 1,
  pause: 2,
  resume: 3,
  clear: 4,
  refresh: 5,
  look: 6,
  split: 7,
  importance: 8,
  people: 9,
  stop_reading: 10,
}

type StaticAction = Exclude<MenuAction, 'importance' | 'people' | 'stop_reading'>

export interface MenuItem {
  itemID: number
  itemName: string
}

/** Для input/normalize.ts: itemID → действие. */
export const menuIds: Record<number, MenuAction> = Object.fromEntries(
  Object.entries(IDS).map(([action, id]) => [id, action as MenuAction]),
)

const modes = (byPeople: boolean): MenuItem[] => [
  { itemID: IDS.importance, itemName: copy.menu.importance(!byPeople) },
  { itemID: IDS.people, itemName: copy.menu.people(byPeople) },
]

export function menuItems(s: AppState): MenuItem[] {
  // Режимы списка Входящих (S3/S4): текущий помечен ●. На S4 других пунктов нет.
  if (s.screen === 'people') return modes(true)
  const toggle: MenuAction = s.status.agent === 'paused' ? 'resume' : 'pause'
  const actions: StaticAction[] = ['command', toggle, 'clear', 'refresh']
  if (canSplit(s)) actions.unshift('split')
  if (canLook(s)) actions.unshift('look')
  const items = actions.map((a) => ({ itemID: IDS[a], itemName: copy.menu[a as StaticAction] }))
  if (s.screen === 'card' && s.errandItem === null && (s.agentId ?? 'inbox') === 'inbox')
    items.splice(
      items.findIndex((i) => i.itemID === IDS.command),
      0,
      ...modes(false),
      { itemID: IDS.stop_reading, itemName: copy.menu.stopReading },
    )
  return items
}
