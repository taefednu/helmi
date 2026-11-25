import { z } from 'zod'

const schema = z.object({
  VITE_NOD_MODE: z.enum(['mock', 'live', 'replay']).default('mock'),
  VITE_NOD_API_URL: z.string().url().default('http://localhost:8787'),
  VITE_NOD_WS_URL: z.string().url().default('ws://localhost:8787/ws'),
  VITE_NOD_DEMO_NOW: z.string().datetime({ offset: true }).default('2026-11-26T15:05:00+05:00'),
})

const parsed = schema.parse(import.meta.env)

/** Единственное место, где читается import.meta.env. */
export const config = {
  mode: parsed.VITE_NOD_MODE,
  apiUrl: parsed.VITE_NOD_API_URL,
  wsUrl: parsed.VITE_NOD_WS_URL,
  demoNow: new Date(parsed.VITE_NOD_DEMO_NOW),
} as const
