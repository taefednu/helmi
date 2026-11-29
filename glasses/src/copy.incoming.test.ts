import { describe, expect, it } from 'vitest'
import { dictionaries } from './copy'

/** Серия в триаже/агенте идёт без имени: строка не обещает карточку, которой ещё нет. */
describe('idle.incoming', () => {
  it.each([
    ['en', 'Reading messages…', 'Reading messages: 3'],
    ['ru', 'Читаю сообщения…', 'Читаю сообщения: 3'],
  ] as const)('%s: без имени — «читаю», с именем — «пишет»', (lang, one, many) => {
    const f = dictionaries[lang].idle.incoming
    expect(f(0)).toBe('')
    expect(f(1)).toBe(one)
    expect(f(3, 'Sam')).toBe(many)
    expect(f(1, 'Sam')).toMatch(/Sam/)
  })
})
