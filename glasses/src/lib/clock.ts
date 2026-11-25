import { config } from '../config'

/** В mock время фиксировано (config.demoNow), иначе настоящее. */
export function now(): Date {
  return config.mode === 'mock' ? new Date(config.demoNow) : new Date()
}
