import { config } from '../config'

export type Clock = (() => Date) & { sync(serverNow: string): void }

/**
 * mock: время заморожено на demoNow. replay: часы сервера — смещение от `hello.now`, обновляется при
 * каждом hello (до первого hello — настоящие). live: настоящее.
 */
export function createClock(
  mode: 'mock' | 'live' | 'replay',
  demoNow: Date,
  wall: () => number = () => Date.now(),
): Clock {
  let offset = 0
  const clock = () =>
    mode === 'mock' ? new Date(demoNow) : new Date(wall() + (mode === 'replay' ? offset : 0))
  clock.sync = (serverNow: string): void => {
    const t = Date.parse(serverNow)
    if (mode === 'replay' && !Number.isNaN(t)) offset = t - wall()
  }
  return clock
}

export const now = createClock(config.mode, config.demoNow)
