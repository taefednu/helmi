import { StartUpPageCreateResult, waitForEvenAppBridge } from '@evenrealities/even_hub_sdk'
import { createApp } from './app'
import { initialState } from './state/machine'
import type { NodApi } from './api/client'
import { createLiveApi } from './api/live'
import { createMockApi } from './api/mock'
import { createMic } from './audio/mic'
import { createPhone } from './phone'
import { MENU_BACKGROUND_GRACE_MS, TICK_MS, config } from './config'
import { phoneCopy } from './copy'
import { now } from './lib/clock'
import { seedReceipts } from './mocks/seed'
import { lenientMic, previewEvents, previewMic, previewStart } from './mocks/preview'
import { toAppEvent } from './input/normalize'
import { createStore, onLifecycle } from './storage/store'
import { createRenderer } from './ui/render'
import { menuIds } from './ui/menu'

const bridge = await waitForEvenAppBridge()

// Тихий клиент для preview: никаких входящих карточек по таймеру, состояние детерминировано.
const quietApi: NodApi = {
  connect: () => () => undefined,
  fetchQueue: () => Promise.reject(new Error('offline')),
  decide: () => Promise.resolve(),
  look: () => Promise.resolve(),
  split: () => Promise.resolve(),
  stopReading: () => Promise.resolve(),
  receipt: (id) => {
    const r = seedReceipts().find((x) => x.id === id)
    return r ? Promise.resolve(r) : Promise.reject(new Error('unknown_receipt'))
  },
  itemAct: () => Promise.resolve(),
  itemDismiss: () => Promise.resolve(),
  clientState: () => undefined,
  setAgent: () => Promise.resolve(),
  clearQueue: () => Promise.resolve(),
  agentCreate: () => Promise.resolve(),
  audioStart: () => undefined,
  audioFrame: () => undefined,
  audioEnd: () => undefined,
  audioCancel: () => undefined,
}
const mock = config.mode === 'mock'
// Телефонный экран плагина: страницы /m бэкенда с токеном очков (phone-in-plugin.md §2).
const phoneMount = document.getElementById('app')
const phone =
  phoneMount && config.mode === 'live' && config.pluginPhone && !config.preview
    ? createPhone({
        apiUrl: config.apiUrl,
        mount: phoneMount,
        onUnauthorized: () => api.tokenInvalid?.(),
      })
    : null
const preview = config.preview
const realStore = createStore(bridge)
const api: NodApi = preview
  ? quietApi
  : config.mode === 'mock'
    ? createMockApi()
    : createLiveApi({
        mode: config.mode,
        apiUrl: config.apiUrl,
        wsUrl: config.wsUrl,
        // Внутри Even (есть телефонный экран): без токена вход без кода; отказ 429 — текст на телефоне, код остаётся.
        ...(phone &&
          config.pluginSignin && {
            signin: {
              onRefused: (reason) =>
                phone.say(reason === 'full' ? phoneCopy().signinFull : phoneCopy().signinBusy),
            },
          }),
        tokens: {
          loadToken: () => realStore.loadToken(),
          clearToken: async () => {
            await realStore.clearToken()
            phone?.reset() // токен сброшен: телефонный экран не держит чужой пользователь
          },
          saveToken: async (t) => {
            await realStore.saveToken(t)
            phone?.start(t) // свежее спаривание: телефонный экран открывается сразу
          },
        },
        onServerNow: (iso) => now.sync(iso),
      })

let created = false
const renderer = createRenderer(
  {
    createStartUpPageContainer: async (c) => {
      const r = await bridge.createStartUpPageContainer(c)
      created = r === StartUpPageCreateResult.success
      return r
    },
    rebuildPageContainer: (c) => bridge.rebuildPageContainer(c),
    textContainerUpgrade: (c) => bridge.textContainerUpgrade(c),
    updateImageRawData: (d) => bridge.updateImageRawData(d),
  },
  undefined,
  (parts, size, tone) => api.builtAvatar?.(parts, size, tone) ?? Promise.resolve(null),
)

// S9/S10: главная фраза не зависит от данных; кадры готовим до первого жеста, чтобы экран вставал мгновенно.
const warmBase = initialState('idle')
renderer.warm({ ...warmBase, screen: 'thinking' })
for (const context of [undefined, 'home'])
  renderer.warm({
    ...warmBase,
    screen: 'listening',
    listening: { via: 'hold', purpose: 'command', returnTo: 'idle', ...(context && { context }) },
  })

const realMic = createMic(
  bridge,
  (pcm) => api.audioFrame(pcm),
  (level) => void app.dispatch({ kind: 'audio_level', level }),
)
// replay: бэкенд игнорирует PCM, так что демо без микрофона (симулятор) проходит как в mock
const mic = preview ? previewMic : mock || config.mode === 'replay' ? lenientMic(realMic) : realMic

const app = createApp({
  api,
  store: preview
    ? {
        load: () => Promise.resolve(null),
        loadToken: () => Promise.resolve(null),
        save: () => Promise.resolve(),
      }
    : realStore,
  mic,
  render: renderer.render,
  shutdown: () => void bridge.shutDownPageContainer(1),
  now,
  // live без токена начинает со спаривания; найденный токен (restored) уводит на idle.
  initial: preview ? previewStart(preview) : config.mode === 'live' ? 'pairing' : undefined,
})

bridge.onEvenHubEvent((event) => {
  const e = toAppEvent(event, menuIds)
  if (e) void app.dispatch(e)
})
onLifecycle(bridge, (fg) => {
  // Симулятор шлёт FOREGROUND_EXIT сразу после клика по меню: это не уход в фон, флаг не сбрасываем.
  if (fg || app.state().menuMs >= MENU_BACKGROUND_GRACE_MS) api.clientState(fg)
  if (fg) {
    app.refresh()
    api.probe?.()
  } else void app.dispatch({ kind: 'background' })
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
// Токен уже есть (не первый запуск): телефонный экран открывается сразу; нет токена — после спаривания.
const phoneToken = phone ? await realStore.loadToken() : null
if (phoneToken) phone?.start(phoneToken)
if (preview) for (const e of previewEvents(preview, config.demoNow)) await app.dispatch(e)
if (created) console.log('[nod] ready')
