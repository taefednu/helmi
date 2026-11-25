import { config } from '../config'

/**
 * mock: время заморожено на demoNow. replay: идёт от demoNow (= meta.now сценария бэкенда), иначе
 * возраст карточек считался бы по настоящим часам против часов сценария. live: настоящее.
 */
export function createClock(
  mode: 'mock' | 'live' | 'replay',
  demoNow: Date,
  tick: () => number = () => performance.now(),
): () => Date {
  const t0 = tick()
  if (mode === 'mock') return () => new Date(demoNow)
  if (mode === 'replay') return () => new Date(demoNow.getTime() + tick() - t0)
  return () => new Date()
}

export const now = createClock(config.mode, config.demoNow)
