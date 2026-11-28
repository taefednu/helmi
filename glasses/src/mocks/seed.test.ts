import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import { Card, Item, Status } from '../api/types'
import { setLang } from '../copy'
import { config } from '../config'
import { edgeCases, seed, seedItems } from './seed'

describe('seed', () => {
  const s = seed(new Date('2026-11-26T10:05:00Z'))
  const all = [s.incoming, ...s.queue, ...s.commands]

  it('every card and status parse', () => {
    for (const c of all) expect(() => Card.parse(c)).not.toThrow()
    expect(() => Status.parse(s.status)).not.toThrow()
    expect(s.status.waiting).toBe(s.queue.length)
  })
  it('has unique ids', () => {
    expect(new Set(all.map((c) => c.id)).size).toBe(all.length)
  })
  it('covers awkward cases', () => {
    expect(s.queue.some((c) => c.from.length === 24)).toBe(true)
    expect(s.queue.some((c) => c.from.includes('(group)'))).toBe(true)
    expect(s.queue.some((c) => /^\p{Extended_Pictographic}+$/u.test(c.preview))).toBe(true)
    expect(s.queue.some((c) => c.gist.includes("so'ramoqda"))).toBe(true)
    expect(s.queue.some((c) => c.actions.length === 2)).toBe(true)
  })
  it('the photo card gist follows the language (no English service words in ru)', () => {
    setLang('ru')
    const ru = seed(new Date('2026-11-26T10:05:00Z')).queue.find((c) => c.has_photo)
    setLang(config.lang)
    expect(ru?.gist).toBe('Фото с подписью: «это тот договор?»')
  })
  it('INV-8: a single tg.send_link card previews exactly what the executor sends (text\\nurl, or url alone)', () => {
    const replay = readFileSync(
      new URL('../../../tools/replay/demo.jsonl', import.meta.url),
      'utf8',
    )
      .split('\n')
      .filter(Boolean)
      .flatMap((l) => (JSON.parse(l) as { cards?: unknown[] }).cards ?? []) as Card[]
    const links = [...all, ...replay].filter(
      (c) => c.actions.length === 1 && c.actions[0]?.kind === 'tg.send_link',
    )
    expect(links.length).toBeGreaterThanOrEqual(3)
    for (const c of links) {
      const a = c.actions[0]
      if (a?.kind === 'tg.send_link') expect(c.preview).toBe(a.text ? `${a.text}\n${a.url}` : a.url)
    }
  })
  it('is relative to the given now', () => {
    const t = Date.parse(s.queue[0]?.created_at ?? '')
    expect(t).toBeLessThan(Date.parse('2026-11-26T10:05:00Z'))
    expect(Date.parse(s.incoming.created_at)).toBe(Date.parse('2026-11-26T10:05:00Z'))
  })
  it('edge cases are valid', () => {
    expect(edgeCases.emptyQueue).toEqual([])
    const many = edgeCases.manyCards()
    expect(many).toHaveLength(50)
    expect(new Set(many.map((c) => c.id)).size).toBe(50)
    for (const c of many) expect(() => Card.parse(c)).not.toThrow()
  })
})

describe('seedItems', () => {
  const items = seedItems(new Date('2026-11-26T10:05:00Z'))
  it('every item parses, ids are unique, four agents are covered', () => {
    for (const i of items) expect(() => Item.parse(i)).not.toThrow()
    expect(new Set(items.map((i) => i.id)).size).toBe(items.length)
    expect([...new Set(items.map((i) => i.agent_id))].sort()).toEqual([
      'clients',
      'digest',
      'errands',
      'pitcher',
    ])
  })
  it('covers all five states', () => {
    expect([...new Set(items.map((i) => i.state))].sort()).toEqual(
      ['done', 'failed', 'needs_you', 'waiting', 'working'].sort(),
    )
  })
})

describe('seed language follows VITE_NOD_LANG', () => {
  it.each([
    ['ru', 'Поручения', 'Встреча с Alina в субботу'],
    ['en', 'Errands', 'Meet Alina on Saturday'],
  ])('%s: tiles, items and receipts are in one language', async (lang, errands, title) => {
    vi.stubEnv('VITE_NOD_LANG', lang)
    vi.resetModules()
    const m = await import('./seed')
    const now = new Date('2026-11-26T10:05:00Z')
    expect(m.seedAgents(now)[1]?.name).toBe(errands)
    expect(m.seedItems(now)[0]?.title).toBe(title)
    expect(/[а-яё]/i.test(m.seedReceipts(now)[0]?.text ?? '')).toBe(lang === 'ru')
    expect(/[а-яё]/i.test(m.seed(now).incomingSteps.join(''))).toBe(lang === 'ru')
    vi.unstubAllEnvs()
  })
})
