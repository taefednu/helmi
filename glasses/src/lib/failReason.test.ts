import { afterEach, describe, expect, it, vi } from 'vitest'
import { FAIL_SIGNS } from '../api/types'
import { config } from '../config'
import { copy, setLang } from '../copy'
import { failReason } from './failReason'

// Фразы бэкенда как они уходят: backend/nod/phrases.py и executor.py _SEND_*
const RAW: Record<(typeof FAIL_SIGNS)[number][0], string[]> = {
  tgUnavailable: ['Telegram unavailable', 'Telegram недоступен'],
  tgOff: ["Telegram isn't connected", 'Telegram не подключён'],
  googleOff: ["Google isn't connected", 'Google не подключён'],
  chatNotAllowed: ['Chat not allowed', 'Чат не разрешён'],
  calFailed: ['Calendar failed', 'Календарь не ответил'],
  notSupported: ['Not supported', 'Не поддерживается'],
  sendFailed: ["Couldn't send to Anna. Retry?", 'Не получилось отправить Анне. Повторить?'],
  sendUnsure: [
    'Not sure it reached Anna. Check Telegram.',
    'Не знаю, ушло ли Анне. Проверь в Telegram.',
  ],
  sentPart: ['Sent part; calendar failed', 'Часть отправлена; календарь не ответил'],
  aiOff: ['Agent: ai_off', 'Агент: telegram_off'],
  paused: ['Agent: paused', 'Агент: paused'],
  aiDown: ['Agent: model_error', 'Агент: refusal'],
  timeout: ['Agent: timeout', 'Агент: timeout'],
}

afterEach(() => {
  vi.restoreAllMocks()
  setLang(config.lang)
})

describe('failReason', () => {
  it('every known sign has its own phrase, en and ru', () => {
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      const seen = new Set<string>()
      for (const [key] of FAIL_SIGNS) {
        for (const raw of RAW[key]) expect(failReason(raw)).toBe(copy.failed.reasons[key])
        expect(copy.failed.reasons[key]).not.toBe(copy.failed.unknown)
        seen.add(copy.failed.reasons[key])
      }
      expect(seen.size).toBe(FAIL_SIGNS.length)
    }
  })

  it('unknown raw text is not shown, only logged', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    expect(failReason('Traceback: ValueError at line 3')).toBe(copy.failed.unknown)
    expect(warn).toHaveBeenCalledOnce()
  })
})
