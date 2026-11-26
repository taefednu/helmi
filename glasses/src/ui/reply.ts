import type { Action, Card } from '../api/types'
import { copy } from '../copy'
import { graphemes, renderable } from '../lib/budget'

/** Символов в строке `prev` (ширина 576 px, шрифт не моноширинный: запас) и строк на странице (высота 104 px). */
export const REPLY_LINE = 46
export const REPLY_LINES = 3
/** Строк входящего на странице `msg` (576×84 px): замер по скриншоту, S2-incoming-long.png. */
export const MSG_LINES = 3
/** Строк ответа на странице S5 (контейнер `text` 184 px при padding 4, ≈ 27 px на строку). */
export const SEND_LINES = 6

const bodyOf = (a: Action): string => {
  switch (a.kind) {
    case 'tg.send_message':
    case 'reminder.create':
      return a.text
    case 'tg.send_link':
      return a.url
    case 'cal.create_event':
      return a.title
  }
}

/** Строки-срезы оригинала (склейка = текст): перенос по \n и пробелу, иначе по ширине. */
export function wrapLines(text: string, perLine = REPLY_LINE): string[] {
  const g = graphemes(text)
  const lines: string[] = []
  for (let i = 0; i < g.length;) {
    const win = g.slice(i, i + perLine)
    let n = win.indexOf('\n') + 1
    if (n === 0) {
      n = win.length
      if (i + n < g.length) {
        const sp = win.lastIndexOf(' ')
        if (sp > 0) n = sp + 1
      }
    }
    lines.push(g.slice(i, i + n).join(''))
    i += n
  }
  return lines
}

/** Страницы текста: срезы оригинала, склейка = исходный текст. */
export function paginate(text: string, perPage = REPLY_LINES): string[] {
  const lines = wrapLines(text)
  const pages: string[] = []
  for (let i = 0; i < lines.length; i += perPage) pages.push(lines.slice(i, i + perPage).join(''))
  return pages.length > 0 ? pages : ['']
}

/** Полный текст, который уйдёт: preview; у составной — по строке на действие. */
export function replyText(c: Card): string {
  return c.actions.length < 2
    ? c.preview
    : c.actions.map((a) => copy.card.actionLine(copy.card.kind[a.kind], bodyOf(a))).join('\n')
}

/** Что рисуем: replyText без глифов, которых нет в шрифте (данные карточки не трогаем). */
export const renderText = (c: Card): string => renderable(replyText(c))

export const replyPages = (c: Card, perPage = REPLY_LINES): string[] =>
  paginate(renderText(c), perPage)

/** Страница для контейнера: явные переносы по строкам (контейнер сам по ширине не режет). */
export const showPage = (page: string): string =>
  wrapLines(page)
    .map((l) => l.trimEnd())
    .join('\n')

/**
 * Страницы входящего (`msg`): влезает — целиком, иначе MSG_LINES − 1 строк и «… ещё N строк»
 * последней; следующая страница начинается с первой непоказанной строки. Нет `incoming`
 * (после перезапуска бэкенда) — показываем суть.
 */
export function msgPages(c: Card): string[] {
  const all = wrapLines(renderable(c.incoming || c.gist)).map((l) => l.trimEnd())
  const step = MSG_LINES - 1
  const pages: string[] = []
  for (let i = 0; ; i += step) {
    const left = all.length - i
    if (left <= MSG_LINES) return [...pages, all.slice(i).join('\n')]
    pages.push([...all.slice(i, i + step), copy.card.moreLines(left - step)].join('\n'))
  }
}

/** Шагов чтения: страницы входящего, затем страницы ответа (первая — общая с последней входящего).
 *  S15 («Пауза снята») — один экран: тап сразу отвечает «да». */
export const readPages = (c: Card): number =>
  c.source === 'catch_up' ? 1 : msgPages(c).length + replyPages(c).length - 1

/** Шаг чтения → страница `msg` и страница ответа: сначала листается входящее, потом ответ. */
export function readAt(c: Card, step: number): { msg: number; reply: number } {
  const last = msgPages(c).length - 1
  return { msg: Math.min(step, last), reply: Math.max(0, step - last) }
}
