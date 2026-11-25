import { OsEventTypeList, type EvenHubEvent } from '@evenrealities/even_hub_sdk'
import type { AppEvent, MenuAction } from '../state/events'

type Gesture = Extract<AppEvent, { kind: 'gesture' }>['gesture']

const GESTURES: Partial<Record<OsEventTypeList, Gesture>> = {
  [OsEventTypeList.CLICK_EVENT]: 'tap',
  [OsEventTypeList.SCROLL_TOP_EVENT]: 'swipe_up',
  [OsEventTypeList.SCROLL_BOTTOM_EVENT]: 'swipe_down',
  [OsEventTypeList.DOUBLE_CLICK_EVENT]: 'double_tap',
  [OsEventTypeList.LONG_PRESS_EVENT]: 'long_press',
  [OsEventTypeList.LONG_PRESS_RELEASE_EVENT]: 'long_release',
}

/** Событие SDK → AppEvent. Не жест (foreground, IMU, аудио, пусто) → null. */
export function toAppEvent(
  event: EvenHubEvent,
  menuIds: Record<number, MenuAction>,
): AppEvent | null {
  const menuId = event.menuItemClickEvent?.itemID
  if (menuId !== undefined) {
    const action = menuIds[menuId]
    return action ? { kind: 'menu', action } : null
  }
  const src = event.sysEvent ?? event.textEvent ?? event.listEvent
  if (!src) return null
  // CLICK_EVENT = 0 приходит как undefined (notes «Ввод»): отсутствие типа при наличии события — тап
  const gesture = GESTURES[src.eventType ?? OsEventTypeList.CLICK_EVENT]
  return gesture ? { kind: 'gesture', gesture } : null
}
