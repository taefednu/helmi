import { OsEventTypeList, type EvenAppBridge } from '@evenrealities/even_hub_sdk'
import { z } from 'zod'
import { Card, Status } from '../api/types'

/** Минимальный срез моста: тесты подсовывают фейк. */
export type StoreBridge = Pick<EvenAppBridge, 'getLocalStorage' | 'setLocalStorage'>
export type LifecycleBridge = Pick<EvenAppBridge, 'onEvenHubEvent'>

export const SNAPSHOT_KEY = 'nod.snapshot'
export const TOKEN_KEY = 'nod.token'
// В .d.ts SDK лимита на значение нет — консервативные 64 КБ (UTF-8 байты).
export const MAX_SNAPSHOT_BYTES = 64 * 1024

const SnapshotSchema = z.object({
  version: z.literal(1),
  savedAt: z.string(),
  queue: z.array(Card),
  status: Status.nullable(),
})
export type Snapshot = z.infer<typeof SnapshotSchema>

const byteLength = (s: string): number => new TextEncoder().encode(s).length

// Логируем только имя ошибки/причину: тексты карточек — переписка, в логи нельзя.
const warn = (what: string, e?: unknown): void =>
  console.warn(`[store] ${what}`, e instanceof Error ? e.name : '')

/** Оставляет самые новые карточки, пока JSON влезает в лимит. */
function fit(snapshot: Snapshot): string {
  const queue = [...snapshot.queue]
  for (;;) {
    const json = JSON.stringify({ ...snapshot, queue })
    if (queue.length === 0 || byteLength(json) <= MAX_SNAPSHOT_BYTES) return json
    let oldest = 0 // ponytail: O(n²) по очереди, очередь — десятки карточек
    queue.forEach((c, i) => {
      if (Date.parse(c.created_at) < Date.parse(queue[oldest]?.created_at ?? c.created_at))
        oldest = i
    })
    queue.splice(oldest, 1)
  }
}

export function createStore(bridge: StoreBridge) {
  return {
    async load(): Promise<Snapshot | null> {
      try {
        const raw = await bridge.getLocalStorage(SNAPSHOT_KEY)
        if (!raw) return null
        const parsed = SnapshotSchema.safeParse(JSON.parse(raw))
        if (!parsed.success) {
          warn('snapshot rejected')
          return null
        }
        return parsed.data
      } catch (e) {
        warn('load failed', e)
        return null
      }
    },

    async save(snapshot: Snapshot): Promise<void> {
      try {
        await bridge.setLocalStorage(SNAPSHOT_KEY, fit(snapshot))
      } catch (e) {
        warn('save failed', e)
      }
    },

    async loadToken(): Promise<string | null> {
      try {
        return (await bridge.getLocalStorage(TOKEN_KEY)) || null
      } catch (e) {
        warn('token load failed', e)
        return null
      }
    },

    async clearToken(): Promise<void> {
      try {
        await bridge.setLocalStorage(TOKEN_KEY, '') // loadToken читает '' как «токена нет»
      } catch (e) {
        warn('token clear failed', e)
      }
    },

    async saveToken(token: string): Promise<void> {
      try {
        await bridge.setLocalStorage(TOKEN_KEY, token)
      } catch (e) {
        warn('token save failed', e)
      }
    },
  }
}

/** cb(true) — плагин вернулся на передний план, cb(false) — ушёл. Возвращает отписку. */
export function onLifecycle(bridge: LifecycleBridge, cb: (fg: boolean) => void): () => void {
  return bridge.onEvenHubEvent((event) => {
    const t = event.sysEvent?.eventType
    if (t === OsEventTypeList.FOREGROUND_ENTER_EVENT) cb(true)
    else if (t === OsEventTypeList.FOREGROUND_EXIT_EVENT) cb(false)
  })
}
