import type { Card, DraftAnswer, Receipt, ServerEvent } from './types'

/** Спаривание (только live): код и адрес для экрана PAIRING; code=null — код ещё запрашивается. */
export interface PairingInfo {
  code: string | null
  url: string
}

/**
 * Клиент бэкенда. Одна форма для mock (`mock.ts`, фаза 1) и live (`live.ts`, фаза 2):
 * машина состояний и main.ts не знают, какой из них работает.
 */
export interface NodApi {
  /** Подключиться; первым событием всегда приходит `hello`. Возвращает отписку. */
  connect(
    onEvent: (event: ServerEvent) => void,
    onConnection: (up: boolean) => void,
    onPairing?: (info: PairingInfo) => void,
  ): () => void
  /** Возврат на передний план: проверить сокет (ping/переподключение). */
  probe?(): void
  /** Бэкенд телефонных страниц ответил 401: токен недействителен, стереть и спариться заново. */
  tokenInvalid?(): void
  /** Перечитать очередь (все активные: thinking, pending, approved, executing): `Refresh` в меню и возврат из фона. */
  fetchQueue(): Promise<Card[]>
  decide(
    cardId: string,
    decision: 'approve' | 'skip' | 'undo' | 'retry',
    version: number,
  ): Promise<void>
  /** «Show photo to AI»: бэкенд качает фото серии, перерисовывает черновик, шлёт card.update (thinking → pending). */
  look(cardId: string, version: number): Promise<void>
  /** «Split»: серия из ≥ 2 сообщений → исходная карточка skipped, по сообщению приходят новые card.new. */
  split(cardId: string, version: number): Promise<void>
  /** «Больше не читать этот чат» (F27): бэкенд закрывает карточки чата, ответ — card.update skipped. */
  stopReading(cardId: string): Promise<void>
  setAgent(state: 'live' | 'paused'): Promise<void>
  clearQueue(): Promise<void>
  /** S7 ▶ у дела без карточки («Напомнить им сейчас?»): бэкенд готовит карточку, ответ — item.upsert. */
  itemAct(itemId: string): Promise<void>
  /** S7 заметка агента, тап «Понял»: бэкенд закрывает дело (done), ответ — item.upsert. */
  itemDismiss(itemId: string): Promise<void>
  /** Чек «что ушло» (S8): GET /api/receipts/{id}; нет такого (404) → отказ. */
  receipt(id: string): Promise<Receipt>
  /** PNG собранного аватара (F31b) для картинки-контейнера: base64; нет сети/аватара → null (очки покажут героя). */
  builtAvatar?(
    parts: Record<string, string | number>,
    size: number,
    tone: 'bright' | 'dim',
  ): Promise<string | null>
  /** Helmi на переднем плане / нет: пока true, бот не шлёт уведомления. Уходит и после каждого hello. */
  clientState(foreground: boolean): void
  /** Голос: start → кадры PCM s16le 16 кГц → end. */
  audioStart(
    purpose: 'command' | 'edit' | 'agent',
    cardId?: string,
    agent?: { agentId: string; itemId: string },
    /** purpose 'command': 'home' → создать агента (S11), `<agent_id>` → править агента (S12). */
    context?: string,
  ): void
  /** Тап на S11: создать агента из черновика (`agent.create`); ответ — `agent.created` и `agents`. */
  agentCreate(draftId: string, answers?: DraftAnswer[]): Promise<void>
  audioFrame(pcm: Uint8Array): void
  audioEnd(): void
  /** Отмена записи (двойной тап в LISTENING). Шлёт `audio.cancel`. */
  audioCancel(): void
}
