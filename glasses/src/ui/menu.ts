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
}

export interface MenuItem {
  itemID: number
  itemName: string
}

/** Для input/normalize.ts: itemID → действие. */
export const menuIds: Record<number, MenuAction> = Object.fromEntries(
  Object.entries(IDS).map(([action, id]) => [id, action as MenuAction]),
)

export function menuItems(s: AppState): MenuItem[] {
  const toggle: MenuAction = s.status.agent === 'paused' ? 'resume' : 'pause'
  const actions: MenuAction[] = ['command', toggle, 'clear', 'refresh']
  if (canSplit(s)) actions.unshift('split')
  if (canLook(s)) actions.unshift('look')
  return actions.map((a) => ({ itemID: IDS[a], itemName: copy.menu[a] }))
}
