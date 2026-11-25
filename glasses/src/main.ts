import { StartUpPageCreateResult, waitForEvenAppBridge } from '@evenrealities/even_hub_sdk'
import { createApp } from './app'
import type { NodApi } from './api/client'
import { createMockApi } from './api/mock'
import { createMic } from './audio/mic'
import { TICK_MS, config } from './config'
import { now } from './lib/clock'
import { lenientMic, previewEvents, previewMic, previewStart } from './mocks/preview'
import { toAppEvent } from './input/normalize'
import { createStore, onLifecycle } from './storage/store'
import { createRenderer } from './ui/render'
import { menuIds } from './ui/menu'

const bridge = await waitForEvenAppBridge()

// ponytail: живой клиент придёт в фазе 2 (src/api/live.ts); пока live/replay стартуют в OFFLINE.
const offlineApi: NodApi = {
  connect: () => () => undefined,
  fetchQueue: () => Promise.reject(new Error('offline')),
  decide: () => Promise.resolve(),
  setAgent: () => Promise.resolve(),
  clearQueue: () => Promise.resolve(),
  audioStart: () => undefined,
  audioFrame: () => undefined,
  audioEnd: () => undefined,
  audioCancel: () => undefined,
}
const mock = config.mode === 'mock'
if (!mock)
  console.warn(`[nod] mode ${config.mode}: live client is not implemented, starting OFFLINE`)
const preview = config.preview
// preview: тихий API (без входящих карточек по таймеру) и пустое хранилище — состояние детерминировано.
const api = mock && !preview ? createMockApi() : offlineApi

let created = false
const renderer = createRenderer({
  createStartUpPageContainer: async (c) => {
    const r = await bridge.createStartUpPageContainer(c)
    created = r === StartUpPageCreateResult.success
    return r
  },
  rebuildPageContainer: (c) => bridge.rebuildPageContainer(c),
  textContainerUpgrade: (c) => bridge.textContainerUpgrade(c),
})

const realMic = createMic(
  bridge,
  (pcm) => api.audioFrame(pcm),
  (level) => void app.dispatch({ kind: 'audio_level', level }),
)
const mic = preview ? previewMic : mock ? lenientMic(realMic) : realMic

const app = createApp({
  api,
  store: preview
    ? {
        load: () => Promise.resolve(null),
        loadToken: () => Promise.resolve(null),
        save: () => Promise.resolve(),
      }
    : createStore(bridge),
  mic,
  render: renderer.render,
  shutdown: () => void bridge.shutDownPageContainer(1),
  now,
  initial: preview ? previewStart(preview) : undefined,
})

bridge.onEvenHubEvent((event) => {
  const e = toAppEvent(event, menuIds)
  if (e) void app.dispatch(e)
})
onLifecycle(bridge, (fg) => {
  if (fg) app.refresh()
  else void app.dispatch({ kind: 'background' })
})

// Таймеры экранов идут по реальному времени, не по clock.now() (в mock оно заморожено).
let last = performance.now()
// В preview тиков нет: DONE/FAILED не должны сами уходить с экрана до скриншота.
if (!preview)
  setInterval(() => {
    const t = performance.now()
    void app.dispatch({ kind: 'tick', elapsedMs: t - last })
    last = t
  }, TICK_MS)

await app.start()
if (preview) for (const e of previewEvents(preview, config.demoNow)) await app.dispatch(e)
if (!mock) await app.dispatch({ kind: 'connection', up: false })
if (created) console.log('[nod] ready')
