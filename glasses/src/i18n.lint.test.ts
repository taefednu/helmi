import { readdirSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { dictionaries } from './copy'

/**
 * F33 (docs/product/i18n.md §4): текст для человека живёт только в `copy.ts`. Любой другой модуль
 * плагина не содержит строк с кириллицей или с двумя английскими словами подряд. Исключения:
 * `copy.ts` (словарь), тесты, `mocks/` (данные демо), `ui/fixtures.ts` (данные превью),
 * комментарии и аргументы `console.*` (логи пишем по-английски и без текста людей).
 */
const SRC = new URL('./', import.meta.url)
const SKIP_FILES = new Set(['copy.ts', 'ui/fixtures.ts'])
const SKIP_DIRS = new Set(['mocks'])

function walk(dir: URL, rel = ''): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const path = rel + e.name
    if (e.isDirectory())
      return SKIP_DIRS.has(e.name) ? [] : walk(new URL(`${e.name}/`, dir), `${path}/`)
    const skip = !path.endsWith('.ts') || path.endsWith('.test.ts') || SKIP_FILES.has(path)
    return skip ? [] : [path]
  })
}

const LITERAL = /'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g

/**
 * Не текст для людей, у каждого пункта своя причина:
 * - вызовы логов `console.*`, `warn(`, `logFail(` и `new Error(`: английский для разработчика;
 * - `message: '…'` в `error` протокола: очки показывают текст по `code`, из `copy.ts`;
 * - PHOTO_UNAVAILABLE / SPLIT_UNAVAILABLE: сверка с текстом `error` бэкенда, не вывод на экран.
 */
const NOT_UI = [
  /\b(?:console\.\w+|warn|logFail)\((?:[^()]|\([^()]*\))*\)/g,
  /new Error\((?:[^()]|\([^()]*\))*\)/g,
  /\bmessage:\s*(?:'[^'\n]*'|"[^"\n]*")/g,
  /\b(?:PHOTO|SPLIT)_UNAVAILABLE = (?:'[^'\n]*'|"[^"\n]*")/g,
]

/** Без комментариев и исключений выше (один уровень скобок внутри вызова). */
export function strip(src: string): string {
  return NOT_UI.reduce((s, re) => s.replace(re, ''), src)
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1')
}

export function uiText(src: string): string[] {
  return [...strip(src).matchAll(LITERAL)]
    .map((m) => m[1] ?? m[2] ?? m[3] ?? '')
    .filter((s) => /\p{Script=Cyrillic}/u.test(s) || /[A-Za-z]+\s+[A-Za-z]+/.test(s))
}

describe('no UI text outside copy.ts', () => {
  const files = walk(SRC)

  it('scans the plugin sources', () => expect(files.length).toBeGreaterThan(20))

  it.each(files)('%s', (f) => {
    expect(uiText(readFileSync(new URL(f, SRC), 'utf8'))).toEqual([])
  })

  it('catches a literal that slipped in', () => {
    expect(uiText(`const a = 'Привет'`)).toHaveLength(1)
    expect(uiText('const a = `Sent to ${x}`')).toHaveLength(1)
    expect(uiText(`const a = 'ok' // two words here`)).toEqual([])
    expect(uiText(`console.warn('two words here', x)`)).toEqual([])
  })
})

describe('ru and en dictionaries have the same keys', () => {
  const paths = (v: unknown, p: string, out: string[]): string[] => {
    if (v && typeof v === 'object' && !Array.isArray(v))
      for (const [k, x] of Object.entries(v)) paths(x, p ? `${p}.${k}` : k, out)
    else out.push(p)
    return out
  }

  it('same set of keys', () => {
    expect(paths(dictionaries.ru, '', []).sort()).toEqual(paths(dictionaries.en, '', []).sort())
  })
})
