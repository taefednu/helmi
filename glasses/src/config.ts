import { z } from 'zod'

/** Экраны для скриншотов симулятора: `?preview=<экран>`, только в mock. */
export const PREVIEW_SCREENS = [
  'listening',
  'thinking',
  'pairing',
  'failed',
  'done',
  'sending',
  'offline',
  'incoming',
  'undoing',
  'catch_up',
  // S1/S5/S8 (CP2): плитки агентов, «Ещё N», список остальных, чек, тост отмены
  'home',
  'home_more',
  'agent_card',
  'more',
  'receipt',
  'undone',
  // S6/S7 агентов (CP1.5): список дел и экран дела на моках; вход на S6 до плиток S1 (CP2)
  'errands',
  'clients',
  'pitcher',
  'agent_empty',
  // F2-11 / F2-9: пустые Входящие со строкой «скрыл N» и S4 «по людям»
  'inbox_empty',
  'people',
  'item_needs_you',
  'item_waiting',
  'item_done',
  'item_failed',
  // CP2 G2: удержание на S7 и S9 с шапкой агента (шаги, «Всё ещё думаю…»)
  'item_listening',
  'agent_thinking',
  'agent_slow',
  // F14 (CP4): виды агента — компактный список, суфлёр, следующий кусок суфлёра
  'digest_compact',
  'pitch_prompter',
  'pitch_prompter_next',
  // CP4: S11 «Понял так» после удержания на главном, S12 тост после удержания внутри агента
  'new_agent',
  // F30-4: S11' без пробного прогона — причина вместо строки прогона, «Нанять» нет
  'new_agent_no_trial',
  'remembered',
  // F21-1: S1 после события смены языка (mock: превью с `status.lang`)
  'lang_en',
  'lang_ru',
] as const
export type PreviewScreen = (typeof PREVIEW_SCREENS)[number]

/** Таймеры плагина (мс). Не из env: их значения часть поведения, а не окружения. */
export const TIMERS = {
  recordMs: 20_000,
  thinkingSlowMs: 15_000,
  /** THINKING дольше этого → FAILED: экран не должен висеть вечно. */
  thinkingTimeoutMs: 45_000,
  doneMs: 1_000,
  failedMs: 2_000,
  /** Тост «Отменил, ничего не ушло» (F4-2). */
  toastMs: 1_500,
  /** Тост ««Агент» запомнил» (S12, glasses-ux-v2: 2,5 с). */
  rememberedMs: 2_500,
  /** Тост «Агент создан…» (S11 после тапа): две строки, читаются дольше. */
  createdMs: 3_500,
  /** Только mock: окно отмены после тапа. Настоящее держит сервер (NOD_UNDO_SECONDS) и присылает остаток в undo_ms. */
  mockUndoMs: 5_000,
  /** Бегущая строка статуса выбранной колонки S1': пауза на краях и шаг в один символ. Каждый шаг — пересылка текста по BLE. */
  marqueePauseMs: 1_500,
  marqueeStepMs: 200,
  /** Сколько раз пробежать, потом стоять в начале. */
  marqueeLoops: 2,
} as const
/** Сеть live-клиента (мс). */
export const NET = {
  pingMs: 15_000,
  reconnectBaseMs: 1_000,
  reconnectMaxMs: 15_000,
  pairPollMs: 2_000,
} as const
/** PCM s16le mono, контракт `audio.start`. */
export const AUDIO_SAMPLE_RATE = 16_000 as const
/** Шаг tick-таймера в main.ts. */
export const TICK_MS = 200
/** Тап одобряет карточку, только если она стоит на экране без изменений столько мс. */
export const APPROVE_GUARD_MS = 800

/** Двойной тап на IDLE не закрывает плагин столько мс после ухода с карточки/SENDING/DONE/FAILED (скип 2× не должен выходить). */
export const EXIT_GUARD_MS = 1_500

/** Запас до конца окна отмены (мс): позже undo сервер уже может отклонить, поэтому тап не принимаем. */
export const UNDO_RESERVE_MS = 1_000

/** Телефонный экран после ошибки загрузки сам пробует снова через столько мс (бэкенд вернулся — страница тоже). */
export const PHONE_RETRY_MS = 5_000

/** FOREGROUND_EXIT в течение стольких мс после клика по меню — побочка меню (симулятор), не уход в фон. */
export const MENU_BACKGROUND_GRACE_MS = 500

/** Адрес бэкенда по умолчанию — только для dev и симулятора; в прод-сборке (pack) Vite вырезает его, адрес идёт из env. */
const DEV_API = import.meta.env.PROD ? 'https://api.invalid' : 'http://localhost:8787'
const DEV_WS = import.meta.env.PROD ? 'wss://api.invalid/ws' : 'ws://localhost:8787/ws'

const schema = z.object({
  VITE_NOD_LANG: z.enum(['en', 'ru', 'xx']).default('en'),
  VITE_NOD_MODE: z.enum(['mock', 'live', 'replay']).default('mock'),
  VITE_NOD_API_URL: z.string().url().default(DEV_API),
  VITE_NOD_WS_URL: z.string().url().default(DEV_WS),
  /** off: плагин без токена показывает код сопряжения (очки + браузер /m, стенд владельца), а не входит сам. */
  VITE_NOD_PLUGIN_SIGNIN: z.enum(['on', 'off']).default('on'),
  /** off: телефонный экран плагина пустой (страницы /m — в браузере). Обход: iframe телефона ломает ввод очков в симуляторе (29.11). */
  VITE_NOD_PLUGIN_PHONE: z.enum(['on', 'off']).default('on'),
  VITE_NOD_DEMO_NOW: z.string().datetime({ offset: true }).default('2026-11-26T15:05:00+05:00'),
})

const parsed = schema.parse(import.meta.env)

const query = typeof location === 'undefined' ? '' : location.search
const preview = z
  .enum(PREVIEW_SCREENS)
  .optional()
  .catch(undefined)
  .parse(new URLSearchParams(query).get('preview') ?? undefined)

/** Единственное место, где читаются import.meta.env и query плагина. */
export const config = {
  lang: parsed.VITE_NOD_LANG,
  mode: parsed.VITE_NOD_MODE,
  apiUrl: parsed.VITE_NOD_API_URL,
  wsUrl: parsed.VITE_NOD_WS_URL,
  pluginSignin: parsed.VITE_NOD_PLUGIN_SIGNIN === 'on',
  pluginPhone: parsed.VITE_NOD_PLUGIN_PHONE === 'on',
  demoNow: new Date(parsed.VITE_NOD_DEMO_NOW),
  preview: parsed.VITE_NOD_MODE === 'mock' ? preview : undefined,
} as const
