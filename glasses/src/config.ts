import { z } from 'zod'

/** Экраны для скриншотов симулятора: `?preview=<экран>`, только в mock. */
export const PREVIEW_SCREENS = [
  'listening',
  'thinking',
  'pairing',
  'failed',
  'done',
  'offline',
] as const
export type PreviewScreen = (typeof PREVIEW_SCREENS)[number]

const schema = z.object({
  VITE_NOD_MODE: z.enum(['mock', 'live', 'replay']).default('mock'),
  VITE_NOD_API_URL: z.string().url().default('http://localhost:8787'),
  VITE_NOD_WS_URL: z.string().url().default('ws://localhost:8787/ws'),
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
  mode: parsed.VITE_NOD_MODE,
  apiUrl: parsed.VITE_NOD_API_URL,
  wsUrl: parsed.VITE_NOD_WS_URL,
  demoNow: new Date(parsed.VITE_NOD_DEMO_NOW),
  preview: parsed.VITE_NOD_MODE === 'mock' ? preview : undefined,
} as const
