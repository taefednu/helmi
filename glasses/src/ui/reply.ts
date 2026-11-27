import type { Action, Card } from '../api/types'
import { copy } from '../copy'
import { graphemes, renderable } from '../lib/budget'

/** Символов в строке `prev` (ширина 576 px, шрифт не моноширинный: запас) и строк на странице (высота 104 px). */
export const REPLY_LINE = 46
/** Символов в строке колонки справа от персонажа на S2' (436 px: 46 · 436 / 576, с запасом). Замера на симуляторе нет. */
export const CARD_LINE = 34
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
export function paginate(text: string, perPage = REPLY_LINES, perLine = REPLY_LINE): string[] {
  const lines = wrapLines(text, perLine)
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

/** Страницы ответа на S2: оригинал листается первым, перевод идёт после него и не входит в отправляемый текст.
 *  Перевод начинается с новой страницы, подпись сверху: подпись не бывает последней строкой страницы. */
export const replyShownPages = (c: Card, perPage = REPLY_LINES): string[] => {
  const orig = paginate(renderText(c), perPage, CARD_LINE)
  const tr = c.reply_translation
  return tr
    ? [
        ...orig,
        ...paginate(`${copy.card.translated.forYou}\n${renderable(tr)}`, perPage, CARD_LINE),
      ]
    : orig
}

/** Страница для контейнера: явные переносы по строкам (контейнер сам по ширине не режет). */
const wrapped = (page: string, perLine: number): string =>
  wrapLines(page, perLine)
    .map((l) => l.trimEnd())
    .join('\n')

export const showPage = (page: string): string => wrapped(page, REPLY_LINE)

/** То же для колонки S2' (ширина CARD_LINE). */
export const showCardPage = (page: string): string => wrapped(page, CARD_LINE)

/**
 * Страницы входящего (`msg`): влезает — целиком, иначе MSG_LINES − 1 строк и «… ещё N строк»
 * последней; следующая страница начинается с первой непоказанной строки. Нет `incoming`
 * (после перезапуска бэкенда) — показываем суть.
 */
export function msgPages(c: Card): string[] {
  const orig = wrapLines(renderable(c.incoming || c.gist), CARD_LINE).map((l) => l.trimEnd())
  const tr = c.translation
    ? wrapLines(
        `${copy.card.translated.from(c.thread_lang ?? '')}\n${renderable(c.translation)}`,
        CARD_LINE,
      )
    : []
  const all = [...orig, ...tr.map((l) => l.trimEnd())]
  // Подпись перевода (строка orig.length) не бывает последней строкой страницы: страница короче на строку.
  const label = tr.length > 0 ? orig.length : -1
  const step = MSG_LINES - 1
  const pages: string[] = []
  for (let i = 0; ;) {
    const left = all.length - i
    if (left <= MSG_LINES) return [...pages, all.slice(i).join('\n')]
    const n = i + step === label + 1 ? step - 1 : step
    pages.push([...all.slice(i, i + n), copy.card.moreLines(left - n)].join('\n'))
    i += n
  }
}

/** Шагов чтения: страницы входящего, затем страницы ответа (первая — общая с последней входящего).
 *  S15 («Пауза снята») — один экран: тап сразу отвечает «да». */
export const readPages = (c: Card): number =>
  c.source === 'catch_up' ? 1 : msgPages(c).length + replyShownPages(c).length - 1

/** Шаг чтения → страница `msg` и страница ответа: сначала листается входящее, потом ответ. */
export function readAt(c: Card, step: number): { msg: number; reply: number } {
  const last = msgPages(c).length - 1
  return { msg: Math.min(step, last), reply: Math.max(0, step - last) }
}
