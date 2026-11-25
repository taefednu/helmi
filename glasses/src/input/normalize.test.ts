import {
  List_ItemEvent,
  MenuItemClickEvent,
  OsEventTypeList as T,
  Sys_ItemEvent,
  Text_ItemEvent,
  type EvenHubEvent,
} from '@evenrealities/even_hub_sdk'
import { describe, expect, it } from 'vitest'
import type { MenuAction } from '../state/events'
import { toAppEvent } from './normalize'

const menu: Record<number, MenuAction> = { 1: 'command', 2: 'pause' }
const sys = (eventType?: T): EvenHubEvent => ({ sysEvent: new Sys_ItemEvent({ eventType }) })

describe('toAppEvent', () => {
  it.each([
    [T.CLICK_EVENT, 'tap'],
    [T.SCROLL_TOP_EVENT, 'swipe_up'],
    [T.SCROLL_BOTTOM_EVENT, 'swipe_down'],
    [T.DOUBLE_CLICK_EVENT, 'double_tap'],
    [T.LONG_PRESS_EVENT, 'long_press'],
    [T.LONG_PRESS_RELEASE_EVENT, 'long_release'],
  ] as const)('sysEvent %s -> %s', (eventType, gesture) => {
    expect(toAppEvent(sys(eventType), menu)).toEqual({ kind: 'gesture', gesture })
  })

  it('undefined eventType is a tap, from sys, text and list', () => {
    const tap = { kind: 'gesture', gesture: 'tap' }
    expect(toAppEvent(sys(undefined), menu)).toEqual(tap)
    expect(toAppEvent({ textEvent: new Text_ItemEvent({ containerID: 1 }) }, menu)).toEqual(tap)
    expect(
      toAppEvent({ listEvent: new List_ItemEvent({ currentSelectItemIndex: 0 }) }, menu),
    ).toEqual(tap)
  })

  it('swipe via textEvent and listEvent', () => {
    expect(
      toAppEvent({ textEvent: new Text_ItemEvent({ eventType: T.SCROLL_TOP_EVENT }) }, menu),
    ).toEqual({
      kind: 'gesture',
      gesture: 'swipe_up',
    })
    expect(
      toAppEvent({ listEvent: new List_ItemEvent({ eventType: T.SCROLL_BOTTOM_EVENT }) }, menu),
    ).toEqual({
      kind: 'gesture',
      gesture: 'swipe_down',
    })
  })

  it('non-gesture system events are null', () => {
    for (const t of [
      T.FOREGROUND_ENTER_EVENT,
      T.FOREGROUND_EXIT_EVENT,
      T.IMU_DATA_REPORT,
      T.SYSTEM_EXIT_EVENT,
    ]) {
      expect(toAppEvent(sys(t), menu)).toBeNull()
    }
  })

  it('menu click: known id -> action, unknown id -> null', () => {
    expect(toAppEvent({ menuItemClickEvent: new MenuItemClickEvent({ itemID: 2 }) }, menu)).toEqual(
      {
        kind: 'menu',
        action: 'pause',
      },
    )
    expect(
      toAppEvent({ menuItemClickEvent: new MenuItemClickEvent({ itemID: 99 }) }, menu),
    ).toBeNull()
  })

  it('empty and audio-only events are null', () => {
    expect(toAppEvent({}, menu)).toBeNull()
    expect(
      toAppEvent({ audioEvent: { audioPcm: new Uint8Array(2) } } as EvenHubEvent, menu),
    ).toBeNull()
  })
})
