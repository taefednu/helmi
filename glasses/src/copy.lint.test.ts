import { readdirSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { dictOf, dictionaries } from './copy'
import { BUDGET, textPx } from './lib/budget'
import { CARD_LINE, REPLY_LINE } from './ui/reply'

/** Линтер копирайта (tz-v2 F6-5, F21-1; glasses-ux-v2 §2): оба языка, все строки очков. */
const seg = new Intl.Segmenter()
const len = (s: string): number => Array.from(seg.segment(s)).length

/** Ширина колонки строк списка, px (innerPx в layout.ts), как в SAMPLES. */
const ROW_PX: Record<string, number> = {
  'idle.tile': 544,
  'agent.row': 400,
  'agent.rowLine': 400,
  'people.row': 544,
}

/** Вызов каждой функции-строки с типичными аргументами; новая функция без записи здесь краснит тест. */
const SAMPLES: Record<string, unknown[]> = {
  'idle.header': [false],
  'idle.clock': [new Date(2026, 10, 26, 9, 5)],
  'idle.waiting': [99],
  'idle.incoming': [1, 'Alina'],
  'idle.footer': [99, true, false],
  'card.meta': [9, 9, 'Alina', '59 minutes ago'],
  'card.hintMore': [2, 3],
  'card.heroHeader': ['Negotiator', 'Errands', '59 minutes ago', '12/12'],
  'card.posShort': [9, 9],
  'card.reply': ['Yes, Thursday at 3 pm works'],
  'card.replyQuote': ['Yes, Thursday at 3 pm works'],
  'card.pick': ['Say it differently'],
  'newAgent.trialOf': [20],
  'card.translated.note': ['uz'],
  'card.translated.draft': ['Thanks, I will wait'],
  'card.metaTo': [9, 9, 'Alina', '59 minutes ago'],
  'card.proposal': ['Reply'],
  'card.header': ['59 minutes ago'],
  'card.pos': [9, 9],
  'card.who': ['Alina', 'Team chat', true],
  'card.moreLines': [12],
  'card.translated.from': ['en'],
  'card.age.min': [59],
  'card.age.hour': [23],
  'card.age.day': [30],
  'card.composite': [['reply', 'event']],
  'card.actionLine': ['reply', 'Ok'],
  'thinking.step': ['reading notes'],
  'thinking.working': ['Meet Alina on Saturday'],
  'done.sentTo': ['Alina'],
  'done.event': ['Sat 16:30'],
  'done.when': ['Sat', '16:30'],
  'sending.to': ['Alina'],
  'sending.toPage': ['Alina', 2, 3],
  'sending.cancelling': ['Alina', 2, 3],
  'sending.countdown': [5],
  'sending.late': [1],
  'idle.tile': [
    true,
    'Поручения · errands name 20',
    'Alina replied, needs your ok today please',
    544,
  ],
  'idle.more': [12],
  'idle.name': ['Переговорщик и ещё слова'],
  'idle.status': ['Alina replied, needs your ok today please'],
  'idle.statusFull': ['Alina replied, needs your ok today please'],
  'idle.hidden': [999],
  'receipt.header': ['Errands'],
  'receipt.who': ['Alina', '10:01', false],
  'receipt.hint': [true],
  'failed.reason': ['Telegram is down'],
  'pairing.open': ['nod.example.com/pair'],
  'pairing.code': ['AB12CD'],
  'agent.row': [true, '★', 'Meeting with Alina on Saturday', 400],
  'agent.rowLine': ['Alina replied, needs your ok', 400],
  'agent.itemHeader': ['Errands', 'Meeting with Alina on Saturday'],
  'agent.chain': ['Inbox', 'Errands', 4],
  'agent.act': ['Offer 16:30'],
  'agent.nowDone': ['Sent at 10:01, Sam read it'],
  'agent.prompter.pos': [2, 5],
  'agent.prompter.head': ['Pitcher', 2, 5],
  'agent.prompter.hint': [false],
  'newAgent.header': ['Clients'],
  'newAgent.pick': [true, 'Only urgent ones'],
  'newAgent.trial': [12, 20],
  'newAgent.hired': ['Clients'],
  'remembered.title': ['Clients'],
  'remembered.what': ['Write dry, no apologies'],
  'agent.hiddenToday': [37],
  'menu.importance': [true],
  'menu.people': [false],
  'people.row': [
    true,
    'Farrukhbek Ismoilkhujaev',
    'Meeting on Thursday about the pilot project',
    544,
  ],
}

function leaves(v: unknown, path: string, out: [string, string][]): [string, string][] {
  if (typeof v === 'string') out.push([path, v])
  else if (typeof v === 'function') {
    const args = SAMPLES[path]
    if (!args) throw new Error(`no sample args for copy function ${path}`)
    out.push([path, String((v as (...a: unknown[]) => unknown)(...args))])
  } else if (Array.isArray(v)) v.forEach((x, i) => leaves(x, `${path}[${i}]`, out))
  else if (v && typeof v === 'object')
    for (const [k, x] of Object.entries(v)) leaves(x, path ? `${path}.${k}` : k, out)
  return out
}

/** Шапка: заголовки экранов и `idle.header`. */
const isHeader = (path: string): boolean => /(^|\.)(title|header)$/.test(path)

/** Сокращения и канцелярский шорткат подсказок (glasses-ux-v2 §2.1–2.2). */
const FORBIDDEN: [string, RegExp][] = [
  ['2× / ×N', /\d\s?×|×\s?\d|×/],
  ['«удерж.»', /удерж\./i],
  ['dotted abbreviation', /\p{L}{1,4}\.(?!\p{L})/u],
  ['TG / CAL', /\b(TG|CAL)\b/],
  ['tap: / hold: / swipe:', /\b(tap|hold|swipe|тап|свайп)\s*:/i],
  ['unit shorthand 3h / 3 ч / 5m / 5 мин', /\d\s?(h|m|min|s|ч|мин|с|сек)(?!\p{L})/iu],
  ['NOD in capitals', /\bNOD\b/],
  ['old product name Nod', /\bNod\b/],
]

/** Шрифт очков: латиница, кириллица, цифры, пунктуация, пробелы и знаки, проверенные в симуляторе. */
const RENDERED = /^[\p{Script=Latin}\p{Script=Cyrillic}\p{N}\p{P}\p{Z}+=~●○◐■□▶▷▲▼◀★☆━─│№▁▂▃▅▆]$/u

describe.each(['en', 'ru'] as const)('copy lint (%s)', (lang) => {
  const all = leaves(dictionaries[lang], '', [])

  it('has strings', () => expect(all.length).toBeGreaterThan(50))

  it('no abbreviations in phrases', () => {
    for (const [path, s] of all)
      for (const [name, re] of FORBIDDEN) {
        // glasses-ux-v2 §3 S6 задаёт «Всё сделано. Новых дел нет.» дословно: точки там — концы фраз.
        if (name === 'dotted abbreviation' && ['agent.empty', 'agent.hiddenToday'].includes(path))
          continue
        expect(s, `${path}: ${name}`).not.toMatch(re)
      }
  })

  it('one line fits BUDGET.line, headers fit BUDGET.header', () => {
    for (const [path, s] of all) {
      // S6 «Сегодня скрыл N сообщений…» дословно из glasses-ux-v2: две строки в контейнере 64 px.
      // S11': пробный прогон — акцентная строка в две строки колонки 408 px.
      if (path === 'agent.hiddenToday' || path === 'newAgent.trial') continue
      // Строки списков режутся по ширине колонки (px), а не по знакам.
      const px = ROW_PX[path]
      if (px !== undefined) {
        expect(textPx(s), `${path}: ${s}`).toBeLessThanOrEqual(px)
        continue
      }
      expect(len(s), `${path}: ${s}`).toBeLessThanOrEqual(
        isHeader(path) ? BUDGET.header : BUDGET.line,
      )
    }
  })

  it('menu items fit BUDGET.menuItem', () => {
    for (const [path, s] of all.filter(([p]) => p.startsWith('menu.')))
      expect(len(s), path).toBeLessThanOrEqual(BUDGET.menuItem)
  })

  it('at most two hints, each «Жест — действие», separated by ·', () => {
    for (const [path, s] of all.filter(([p]) => /hint|held|tapTo|holdTo|release/.test(p)))
      expect(s.split(' · ').length, path).toBeLessThanOrEqual(2)
  })

  it('every glyph renders on the glasses', () => {
    for (const [path, s] of all)
      for (const g of Array.from(seg.segment(s), (x) => x.segment))
        expect(g, `${path}: ${s}`).toMatch(RENDERED)
  })

  it('one word for the long press: no «Удерживай», no «Тап с удержанием», no «Tap and hold»', () => {
    for (const [path, s] of all)
      expect(s, path).not.toMatch(/Удерживай|Тап с удержанием|[Tt]ap and hold/)
  })

  it('no ✓ ✕ ʻ', () => {
    for (const [path, s] of all) expect(s, path).not.toMatch(/[✓✕ʻ]/)
  })
})

describe('copy dictionaries', () => {
  /** Строки, которые только повторяют аргумент или не зависят от языка. */
  const NEUTRAL = new Set([
    'card.actionLine',
    'card.meta',
    'card.proposal',
    'card.heroHeader',
    'card.translated.draft',
    'card.pick',
    'card.posShort',
    'card.replyQuote',
    'agent.row',
    'agent.rowLine',
    'agent.itemHeader',
    'agent.act',
    'agent.nowDone',
    'failed.reason',
    'idle.clock',
    'idle.header',
    'idle.tile',
    'idle.name',
    'idle.status',
    'idle.statusFull',
    'newAgent.pick',
    'people.row',
    'pairing.code',
    'rule',
    'glyph.waiting',
    'glyph.handoff',
    'glyph.check',
    'glyph.clock',
    'glyph.lock',
    'remembered.what',
    'thinking.step',
  ])

  it('ru differs from en in every phrase', () => {
    const en = new Map(leaves(dictionaries.en, '', []))
    const ru = new Map(leaves(dictionaries.ru, '', []))
    const same = [...en].filter(([p, s]) => ru.get(p) === s && /\p{L}{3}/u.test(s)).map(([p]) => p)
    expect(same.filter((p) => !NEUTRAL.has(p))).toEqual([])
  })
})

describe('screens contain no user text', () => {
  const dir = new URL('./ui/screens/', import.meta.url)
  const files = readdirSync(dir).filter((f) => f.endsWith('.ts') && !f.endsWith('.test.ts'))
  const strip = (src: string): string =>
    src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`])\/\/.*$/gm, '$1')

  it('has screen files', () => expect(files.length).toBeGreaterThan(5))

  it.each(files)('%s: no literal with spaces or non-ASCII', (f) => {
    const src = strip(readFileSync(new URL(f, dir), 'utf8'))
    const lits = [
      ...src.matchAll(/'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g),
    ]
    const text = lits.map((m) => m[1] ?? m[2] ?? m[3] ?? '').filter((s) => /\s|\P{ASCII}/u.test(s))
    expect(text).toEqual([])
  })
})

/** P0 27.11: ширина по шрифту очков, а не по числу знаков (кириллица шире латиницы). */
describe.each(['en', 'ru', 'xx'] as const)('copy widths in px (%s)', (lang) => {
  const all = leaves(dictOf(lang), '', [])

  // xx (+40 %) переносит длинные фразы на 2 строки, это законно; одной строкой обязаны влезать en и ru.
  it.skipIf(lang === 'xx')('every line fits the full-width text box (544 px)', () => {
    // «Сегодня скрыл N…» — две строки колонки 408 px, не на всю ширину.
    for (const [path, s] of all.filter(([p]) => p !== 'agent.hiddenToday'))
      for (const line of s.split('\n'))
        expect(textPx(line), `${path}: ${line}`).toBeLessThanOrEqual(REPLY_LINE)
  })

  it('no word is wider than the column (400 px): it could not wrap', () => {
    for (const [path, s] of all)
      for (const word of s.split(/\s+/))
        expect(textPx(word), `${path}: ${word}`).toBeLessThanOrEqual(CARD_LINE)
  })
})
