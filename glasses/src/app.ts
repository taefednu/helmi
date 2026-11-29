import type { NodApi } from './api/client'
import type { ServerEvent } from './api/types'
import type { Snapshot } from './storage/store'
import type { AppEvent, Effect } from './state/events'
import { initialState, OFFLINE, reduce, snapshotOf, type AppState } from './state/machine'

export interface AppDeps {
  api: NodApi
  store: {
    load(): Promise<Snapshot | null>
    loadToken(): Promise<string | null>
    save(snapshot: Snapshot): Promise<void>
  }
  mic: { start(): Promise<boolean>; stop(): Promise<void> }
  render(state: AppState): Promise<void>
  shutdown(): void
  now(): Date
  /** Стартовый экран (preview: pairing не достижим событиями). */
  initial?: 'idle' | 'pairing'
}

// Логируем только имя ошибки: в сообщениях могут быть тексты переписки.
const logFail = (op: string, e: unknown): void =>
  console.error('[nod]', op, e instanceof Error ? e.name : typeof e)

/** Склейка машины состояний с миром: dispatch → reduce → эффекты → render. */
export function createApp(deps: AppDeps) {
  const { api } = deps
  let state = initialState(deps.initial)

  /** Команда не ушла: экран в THINKING не ждёт тайм-аут 45 с, а сразу получает S16 с причиной. */
  function failWait(): void {
    void dispatch({
      kind: 'server',
      event: { type: 'error', payload: { code: 'internal', message: OFFLINE } },
    })
  }

  function run(fx: Effect): void {
    switch (fx.kind) {
      case 'decide':
        api.decide(fx.cardId, fx.decision, fx.version).catch((e: unknown) => {
          logFail('decide failed', e)
          void dispatch({ kind: 'decide_failed', cardId: fx.cardId, decision: fx.decision })
        })
        break
      case 'item_act':
        api.itemAct(fx.itemId).catch((e: unknown) => {
          logFail('item act failed', e)
          void dispatch({ kind: 'item_act_failed', itemId: fx.itemId })
        })
        break
      case 'item_dismiss':
        api.itemDismiss(fx.itemId).catch((e: unknown) => logFail('item dismiss failed', e))
        break
      case 'fetch_receipt':
        api
          .receipt(fx.id)
          .then((receipt) => dispatch({ kind: 'receipt', receipt }))
          .catch((e: unknown) => {
            logFail('receipt failed', e)
            void dispatch({ kind: 'receipt_failed', id: fx.id })
          })
        break
      case 'look':
        api.look(fx.cardId, fx.version).catch((e: unknown) => {
          logFail('look failed', e)
          failWait()
        })
        break
      case 'split':
        api.split(fx.cardId, fx.version).catch((e: unknown) => {
          logFail('split failed', e)
          failWait()
        })
        break
      case 'stop_reading':
        api.stopReading(fx.cardId).catch((e: unknown) => logFail('stop reading failed', e))
        break
      case 'agent':
        api.setAgent(fx.state).catch((e: unknown) => logFail('agent failed', e))
        break
      case 'agent_create':
        api.agentCreate(fx.draftId, fx.answers).catch((e: unknown) => {
          logFail('agent create failed', e)
          failWait()
        })
        break
      case 'clear_queue':
        api.clearQueue().catch((e: unknown) => logFail('clear failed', e))
        break
      case 'fetch_queue':
        refresh()
        break
      case 'mic':
        if (fx.on) {
          api.audioStart(
            fx.purpose ?? 'command',
            fx.cardId,
            fx.agentId !== undefined && fx.itemId !== undefined
              ? { agentId: fx.agentId, itemId: fx.itemId }
              : undefined,
            fx.context,
          )
          const failed = (): void => {
            api.audioCancel()
            void dispatch({ kind: 'mic_failed' })
          }
          deps.mic
            .start()
            .then((ok) => ok || failed())
            .catch((e: unknown) => {
              logFail('mic failed', e)
              failed()
            })
        } else {
          void deps.mic.stop()
          api.audioEnd()
        }
        break
      case 'mic_cancel':
        void deps.mic.stop()
        api.audioCancel()
        break
      case 'shutdown':
        api.clientState(false) // the simulator sends no FOREGROUND_EXIT here: tell the backend itself
        deps.shutdown()
        break
      case 'persist': {
        const s = snapshotOf(state)
        void deps.store.save({
          version: 1,
          savedAt: deps.now().toISOString(),
          queue: s.queue,
          status: s.status,
        })
        break
      }
    }
  }

  function dispatch(event: AppEvent): Promise<void> {
    const r = reduce({ ...state, nowMs: deps.now().getTime() }, event)
    state = r.state
    // Сначала экран, потом эффекты: «● Слушаю…» не ждёт старта микрофона (F18-1, ≤ 300 мс).
    const rendered = deps.render(state)
    r.effects.forEach(run)
    return rendered
  }

  function refresh(): void {
    api
      .fetchQueue()
      .then((queue) => dispatch({ kind: 'queue', queue }))
      .catch((e: unknown) => logFail('fetch failed', e))
  }

  return {
    dispatch,
    /** Возврат плагина на передний план: перечитать очередь. */
    refresh,
    state: (): AppState => state,
    /** Снимок → restored → connect; возвращается после первого render. */
    async start(): Promise<void> {
      const [snap, token] = await Promise.all([deps.store.load(), deps.store.loadToken()])
      await dispatch({
        kind: 'restored',
        snapshot: { queue: snap?.queue ?? [], status: snap?.status ?? undefined, token },
      })
      // phase 2: порядок hello и onConnection(up) не гарантирован; сейчас оба события идемпотентны.
      api.connect(
        (event: ServerEvent) => void dispatch({ kind: 'server', event }),
        (up) => void dispatch({ kind: 'connection', up }),
        (p) => void dispatch({ kind: 'pairing', ...p }),
      )
    },
  }
}
