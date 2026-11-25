import { copy } from '../../copy'
import { currentItem, type AppState } from '../../state/machine'
import { iconOf, nameOf } from './agent'
import { wrapLines } from '../reply'
import type { PageSpec } from './page'

/** Явные переносы по словам: контейнер режет по ширине сам и рвёт «16:00» посередине. */
const wrap = (text: string): string =>
  wrapLines(text)
    .map((l) => l.trimEnd())
    .join('\n')

/** S7: экран дела — было (тускло), сейчас, действие ▶ (ярко). */
export function itemScreen(s: AppState): PageSpec {
  const item = currentItem(s)
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const done = item?.state === 'done'
  // Действие: вопрос агента (needs_you, waiting, failed) или чек у сделанного; у «в работе» действия нет.
  const act = !item
    ? ''
    : done
      ? item.receipt_id !== undefined
        ? copy.agent.receipt
        : ''
      : item.ask !== undefined
        ? copy.agent.act(item.ask)
        : ''
  const hint = s.acted
    ? copy.agent.hint.demo
    : act !== '' && !done
      ? copy.agent.hint.act
      : copy.agent.hint.back
  return {
    menu: false,
    images: [
      { id: 1, name: 'icon', x: 4, y: 8, w: 20, h: 20, icon: iconOf(s.agentId), tone: 'dim' },
    ],
    containers: [
      {
        ...box,
        id: 2,
        name: 'hdr',
        x: 28,
        w: 548,
        y: 0,
        h: 36,
        content: item ? copy.agent.itemHeader(nameOf(s.agentId), item.with) : '',
        brightness: 2,
      },
      { ...box, id: 3, name: 'was', y: 40, h: 56, content: wrap(item?.was ?? ''), brightness: 2 },
      {
        ...box,
        id: 4,
        name: 'now',
        y: 96,
        h: 76,
        content: item ? wrap(done ? copy.agent.nowDone(item.now) : item.now) : '',
        brightness: done ? 2 : 3,
      },
      {
        ...box,
        id: 5,
        name: 'act',
        y: 176,
        h: 68,
        content: act,
        brightness: 4,
        ...(act !== '' && { borderWidth: 1, borderRadius: 6, padding: 8 }),
      },
      { ...box, id: 6, name: 'hint', y: 252, h: 36, content: hint, capture: true, brightness: 1 },
    ],
  }
}
