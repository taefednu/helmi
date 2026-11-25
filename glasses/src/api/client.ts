import type { Card, ServerEvent } from './types'

/**
 * Клиент бэкенда. Одна форма для mock (`mock.ts`, фаза 1) и live (`live.ts`, фаза 2):
 * машина состояний и main.ts не знают, какой из них работает.
 */
export interface NodApi {
  /** Подключиться; первым событием всегда приходит `hello`. Возвращает отписку. */
  connect(onEvent: (event: ServerEvent) => void, onConnection: (up: boolean) => void): () => void
  /** Перечитать очередь (все активные: thinking, pending, approved, executing): `Refresh` в меню и возврат из фона. */
  fetchQueue(): Promise<Card[]>
  decide(cardId: string, decision: 'approve' | 'skip', version: number): Promise<void>
  setAgent(state: 'live' | 'paused'): Promise<void>
  clearQueue(): Promise<void>
  /** Голос: start → кадры PCM s16le 16 кГц → end. */
  audioStart(purpose: 'command' | 'edit', cardId?: string): void
  audioFrame(pcm: Uint8Array): void
  audioEnd(): void
  /** Отмена записи (двойной тап в LISTENING). Шлёт `audio.cancel`. */
  audioCancel(): void
}
