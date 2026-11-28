import { z } from 'zod'
import { AUDIO_SAMPLE_RATE, NET } from '../config'
import type { NodApi, PairingInfo } from './client'
import {
  Card,
  PairStart,
  PairStatus,
  PluginSignin,
  Receipt,
  ServerEvent,
  type ClientEvent,
} from './types'

/** Срез WebSocket, нужный клиенту; тесты подсовывают фейк. */
export interface WsLike {
  readyState: number
  send(data: string | Uint8Array): void
  close(): void
  onmessage: ((ev: { data: unknown }) => void) | null
  onclose: (() => void) | null
  onerror: (() => void) | null
}

export interface LiveTokenStore {
  loadToken(): Promise<string | null>
  saveToken(token: string): Promise<void>
  clearToken(): Promise<void>
}

export interface LiveOptions {
  /** replay: без токена и спаривания. */
  mode: 'live' | 'replay'
  apiUrl: string
  wsUrl: string
  tokens: LiveTokenStore
  createSocket?: (url: string) => WsLike
  fetch?: (url: string, init?: RequestInit) => Promise<Response>
  /**
   * Плагин внутри Even с телефонным экраном: без токена вход без кода (`POST /api/plugin/signin`).
   * Отказ сервера (429: лимит) — в `onRefused`, дальше как раньше: код сопряжения (S20).
   */
  signin?: { onRefused(reason: 'rate_limited' | 'full' | 'other'): void }
  /** Серверное время из каждого hello (часы replay). */
  onServerNow?: (iso: string) => void
}

const WS_OPEN = 1
// ponytail: константа здесь, чтобы не трогать config.ts (вне зоны задачи); перенести в NET при следующей правке конфига.
const PAIR_OFFLINE_AFTER = 3
type Decide = Extract<ClientEvent, { type: 'card.decide' }>

// В логи — только факт: сообщения сервера содержат переписку.
const warn = (what: string): void => console.warn('[nod]', what)

export const TUNNEL_HEADERS = { 'ngrok-skip-browser-warning': '1' } as const

export function createLiveApi(o: LiveOptions): NodApi {
  const live = o.mode === 'live'
  const rawFetch = o.fetch ?? ((url, init) => fetch(url, init))
  // Бесплатный ngrok отдаёт браузерам (WebView очков) HTML-страницу предупреждения вместо API; заголовок её снимает,
  // другим хостам он безвреден (CORS бэкенда разрешает любые заголовки).
  const doFetch: typeof rawFetch = (url, init) =>
    rawFetch(url, {
      ...init,
      headers: { ...TUNNEL_HEADERS, ...(init?.headers as Record<string, string>) },
    })
  const openSocket = o.createSocket ?? ((url) => new WebSocket(url) as unknown as WsLike) // структурно совместим, типы обработчиков DOM шире
  const pairUrl = `${o.apiUrl}/pair`

  let token: string | null = null
  let ws: WsLike | null = null
  let up = false
  let reported: boolean | null = null
  let stopped = true
  let attempt = 0
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let pingTimer: ReturnType<typeof setInterval> | null = null
  let recording = false
  // Плагин стартует на переднем плане: FOREGROUND_ENTER на запуске не гарантирован.
  let foreground = true
  let lastRx = 0
  let drop: (() => void) | null = null
  let pairing = false
  let sink: ((e: ServerEvent) => void) | null = null
  let onConn: ((up: boolean) => void) | null = null
  let onPair: ((p: PairingInfo) => void) | null = null
  // Решения, принятые без связи: уходят один раз после следующего hello.
  const outbox: Decide[] = []

  const sleep = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms))
  const auth = (): Record<string, string> => (token ? { Authorization: `Bearer ${token}` } : {})

  function report(next: boolean): void {
    if (reported === next) return
    reported = next
    onConn?.(next)
  }

  function send(e: ClientEvent): boolean {
    if (!ws || !up || ws.readyState !== WS_OPEN) return false
    ws.send(JSON.stringify(e))
    return true
  }

  const stopPing = (): void => {
    if (pingTimer) clearInterval(pingTimer)
    pingTimer = null
  }
  const clearReconnect = (): void => {
    if (reconnectTimer) clearTimeout(reconnectTimer)
    reconnectTimer = null
  }

  /** Полуоткрытый сокет: от сервера тишина дольше 2×pingMs → закрыть и переподключиться. */
  function dropIfSilent(): boolean {
    if (!up || Date.now() - lastRx <= 2 * NET.pingMs) return false
    drop?.()
    return true
  }

  function schedule(): void {
    if (stopped || reconnectTimer) return
    const delay = Math.min(NET.reconnectMaxMs, NET.reconnectBaseMs * 2 ** attempt++)
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      open()
    }, delay)
  }

  /** Токен отозван или неверен: стереть, показать экран спаривания. */
  async function unpair(): Promise<void> {
    if (!live) return
    const s = ws
    ws = null
    up = false
    reported = null
    stopPing()
    clearReconnect()
    s?.close()
    token = null
    await o.tokens.clearToken()
    void pairLoop()
  }

  /** WS без hello мог закрыть сервер из-за токена; в браузере причины не видно — спросим REST. */
  async function probeAuth(): Promise<void> {
    try {
      const res = await doFetch(`${o.apiUrl}/api/status`, { headers: auth() })
      if (res.status === 401) await unpair()
    } catch {
      // сети нет — обычное переподключение
    }
  }

  function open(): void {
    if (stopped) return
    const url = new URL(o.wsUrl)
    if (token) url.searchParams.set('token', token)
    const sock = openSocket(url.toString())
    ws = sock
    let gotHello = false
    lastRx = Date.now()

    sock.onmessage = (ev) => {
      if (sock !== ws || typeof ev.data !== 'string') return
      lastRx = Date.now()
      let raw: unknown = null
      try {
        raw = JSON.parse(ev.data)
      } catch {
        // невалидный JSON обработает safeParse ниже
      }
      const p = ServerEvent.safeParse(raw)
      if (!p.success) {
        warn('invalid server message skipped')
        return
      }
      const e = p.data
      if (e.type === 'hello') {
        gotHello = true
        up = true
        attempt = 0
        stopPing()
        pingTimer = setInterval(() => {
          if (!dropIfSilent()) send({ type: 'ping', payload: {} })
        }, NET.pingMs)
        o.onServerNow?.(e.payload.now)
        report(true)
        sink?.(e)
        send({ type: 'client.state', payload: { foreground } })
        for (const d of outbox.splice(0)) send(d)
        return
      }
      if (!gotHello) return
      if (e.type === 'error' && e.payload.code === 'unauthorized') {
        void unpair()
        return
      }
      sink?.(e)
    }
    const down = (): void => {
      if (sock !== ws) return
      ws = null
      up = false
      stopPing()
      report(false)
      try {
        sock.close()
      } catch {
        // уже закрыт
      }
      if (!gotHello && live && token) void probeAuth()
      schedule()
    }
    drop = down
    sock.onclose = down
    sock.onerror = down
  }

  async function pairLoop(): Promise<void> {
    if (pairing) return
    pairing = true
    let fails = 0
    let signin = o.signin
    try {
      while (!stopped) {
        onPair?.({ code: null, url: pairUrl })
        try {
          if (signin) {
            const res = await doFetch(`${o.apiUrl}/api/plugin/signin`, { method: 'POST' })
            if (res.status === 201) {
              token = PluginSignin.parse(await res.json()).token
              await o.tokens.saveToken(token)
              open()
              return
            }
            if (res.status !== 429) throw new Error('signin')
            const body: unknown = await res.json().catch(() => null)
            const code = (body as { code?: unknown } | null)?.code
            signin.onRefused(code === 'full' ? 'full' : 'rate_limited')
            signin = undefined // дальше — код сопряжения
          }
          const started = await doFetch(`${o.apiUrl}/api/pair/start`, { method: 'POST' })
          if (!started.ok) throw new Error('pair start')
          const { pair_id, code } = PairStart.parse(await started.json())
          fails = 0
          onPair?.({ code, url: pairUrl })
          for (;;) {
            await sleep(NET.pairPollMs)
            if (stopped) return
            const res = await doFetch(`${o.apiUrl}/api/pair/${encodeURIComponent(pair_id)}`)
            if (!res.ok) break // 404: код истёк (10 мин) — запросим новый
            const st = PairStatus.parse(await res.json())
            if (st.status === 'paired') {
              token = st.token
              await o.tokens.saveToken(st.token)
              open()
              return
            }
          }
        } catch {
          // S20 не висит на «введи код» молча: после 3 неудач — «Нет связи», попытки идут дальше.
          if (++fails === PAIR_OFFLINE_AFTER) onConn?.(false)
          await sleep(NET.reconnectBaseMs)
        }
      }
    } finally {
      pairing = false
    }
  }

  const offline = (): Promise<never> => Promise.reject(new Error('offline'))

  return {
    connect(onEvent, onConnection, onPairing) {
      sink = onEvent
      onConn = onConnection
      onPair = onPairing ?? null
      stopped = false
      reported = null
      attempt = 0
      void (async () => {
        if (live) {
          token = await o.tokens.loadToken()
          if (stopped) return
          if (!token) {
            void pairLoop()
            return
          }
        }
        open()
      })()
      return () => {
        stopped = true
        clearReconnect()
        stopPing()
        const s = ws
        ws = null
        up = false
        s?.close()
        sink = onConn = onPair = null
      }
    },

    probe() {
      if (stopped) return
      if (!ws) {
        // Ждём переподключения: на возврате в приложение не ждём конца паузы.
        if (reconnectTimer) {
          clearReconnect()
          open()
        }
        return
      }
      if (!dropIfSilent()) send({ type: 'ping', payload: {} })
    },

    tokenInvalid: () => void unpair(),

    async fetchQueue() {
      if (live && !token) throw new Error('unpaired')
      const res = await doFetch(`${o.apiUrl}/api/queue`, { headers: auth() })
      if (res.status === 401) {
        void unpair()
        throw new Error('unauthorized')
      }
      if (!res.ok) throw new Error('queue')
      return z.array(Card).parse(await res.json())
    },

    itemAct: (itemId) =>
      send({ type: 'item.act', payload: { item_id: itemId } }) ? Promise.resolve() : offline(),

    itemDismiss: (itemId) =>
      send({ type: 'item.dismiss', payload: { item_id: itemId } }) ? Promise.resolve() : offline(),

    agentCreate: (draftId, answers) =>
      send({
        type: 'agent.create',
        payload: answers ? { draft_id: draftId, answers } : { draft_id: draftId },
      })
        ? Promise.resolve()
        : offline(),

    clientState(fg) {
      foreground = fg
      send({ type: 'client.state', payload: { foreground: fg } })
    },

    async receipt(id) {
      if (live && !token) throw new Error('unpaired')
      const res = await doFetch(`${o.apiUrl}/api/receipts/${encodeURIComponent(id)}`, {
        headers: auth(),
      })
      if (res.status === 401) {
        void unpair()
        throw new Error('unauthorized')
      }
      if (!res.ok) throw new Error(res.status === 404 ? 'unknown_receipt' : 'receipt')
      return Receipt.parse(await res.json())
    },

    async builtAvatar(parts, size, tone) {
      if (live && !token) return null
      // Токен — заголовком, как у остальных REST; в логи ничего: урл содержит только детали аватара.
      const q = new URLSearchParams({
        parts: JSON.stringify(parts),
        size: String(size),
        brightness: tone,
      })
      try {
        const res = await doFetch(`${o.apiUrl}/api/characters/built.png?${q.toString()}`, {
          headers: auth(),
        })
        if (!res.ok) return null
        const bytes = new Uint8Array(await res.arrayBuffer())
        let bin = ''
        for (let i = 0; i < bytes.length; i += 0x8000)
          bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
        return btoa(bin)
      } catch {
        return null
      }
    },

    decide(cardId, decision, version) {
      const d: Decide = { type: 'card.decide', payload: { card_id: cardId, decision, version } }
      if (!send(d)) outbox.push(d)
      return Promise.resolve()
    },

    stopReading(cardId) {
      return send({ type: 'chat.stop_reading', payload: { card_id: cardId } })
        ? Promise.resolve()
        : offline()
    },

    split(cardId, version) {
      return send({ type: 'card.decide', payload: { card_id: cardId, decision: 'split', version } })
        ? Promise.resolve()
        : offline()
    },

    look(cardId, version) {
      return send({ type: 'card.look', payload: { card_id: cardId, version } })
        ? Promise.resolve()
        : offline()
    },

    setAgent: (state) =>
      send({ type: 'agent.set', payload: { state } }) ? Promise.resolve() : offline(),
    clearQueue: () => (send({ type: 'queue.clear', payload: {} }) ? Promise.resolve() : offline()),

    audioStart(purpose, cardId, agent, context) {
      recording = send({
        type: 'audio.start',
        payload: {
          purpose,
          card_id: cardId,
          agent_id: agent?.agentId,
          item_id: agent?.itemId,
          context,
          sample_rate: AUDIO_SAMPLE_RATE,
        },
      })
    },
    audioFrame(pcm) {
      if (recording && ws && up && ws.readyState === WS_OPEN) ws.send(pcm)
    },
    audioEnd() {
      if (recording) send({ type: 'audio.end', payload: {} })
      recording = false
    },
    audioCancel() {
      if (recording) send({ type: 'audio.cancel', payload: {} })
      recording = false
    },
  }
}
