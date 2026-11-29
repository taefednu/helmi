import type { Action, Card } from '../api/types'
import { copy } from '../copy'
import { graphemes, renderable, textPx } from '../lib/budget'
import { CARD_BIG, bigTextSupported, boldWidth, fitRows } from '../lib/bigtext'

/** Ширина строки в колонке на всю ширину (x 12–564), px: 552 минус padding 4 с двух сторон (innerPx(COLS.full)); как в контейнере, иначе он переносит иначе нас. */
export const REPLY_LINE = 544
/** Ширина строки колонки справа от персонажа на S2', px: COL.w 408 минус padding до 4 с двух сторон. */
export const CARD_LINE = 400
export const REPLY_LINES = 3
/** Строк входящего на странице `msg` (576×84 px): замер по скриншоту, S2-incoming-long.png. */
export const MSG_LINES = 3
/** Строк ответа на странице S5 (контейнер `text` 184 px при padding 4, ≈ 27 px на строку). */
export const SEND_LINES = 6

const bodyOf = (a: Action): string => {
  switch (a.kind) {
    case 'tg.send_message':
    case 'gmail.send':
    case 'reminder.create':
      return a.text
    case 'tg.send_link':
      return a.url
    case 'cal.create_event':
      return a.title
  }
}

/** Сколько графем с позиции i влезает в строку шириной maxPx (хотя бы одна; до \n включительно). */
function fitCount(g: string[], i: number, maxPx: number): number {
  let n = 0
  let line = ''
  while (i + n < g.length) {
    const ch = g[i + n] ?? ''
    if (ch === '\n') return n + 1
    if (n > 0 && textPx((line + ch).trimEnd()) > maxPx) return n
    line += ch
    n++
  }
  return n
}

/** Строки-срезы оригинала (склейка = текст): перенос по \n и пробелу, иначе по ширине. Ширина — px шрифта очков. */
export function wrapLines(text: string, maxPx = REPLY_LINE): string[] {
  const g = graphemes(text)
  const lines: string[] = []
  for (let i = 0; i < g.length;) {
    const win = g.slice(i, i + fitCount(g, i, maxPx))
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

/** Получатель: чат первого действия tg.send_*; без него (календарь) null. */
export function recipientOf(c: Card): string | null {
  for (const a of c.actions)
    if (a.kind === 'tg.send_message' || a.kind === 'tg.send_link') return a.chat_title
  return null
}

/** Строка `who`: отправитель, получатель (если другой) и пометка фото/голоса. */
export const whoOf = (c: Card, noFrom = false): string =>
  copy.card.who(c.from, recipientOf(c), c.has_photo === true, c.has_voice === true, noFrom)

/** Суть бэкенда («Sam спрашивает…») сама начинается с имени отправителя, дальше граница слова. */
const gistNamesSender = (c: Card): boolean =>
  !c.incoming &&
  c.translation === undefined &&
  c.from !== '' &&
  c.gist.startsWith(c.from) &&
  !/[\p{L}\p{N}_]/u.test(c.gist.charAt(c.from.length))

/** Строк колонки S2' между шапкой и меню: 7 × ≈ 27 px. Делятся между входящим, сноской, ответом и переводом. */
export const COLUMN_LINES = 7

export interface CardView {
  /** Входящее с отправителем: «Dilshod: …» (перевод, если он есть), урезано под бюджет колонки. */
  msg: string
  /** Тусклая сноска «translated from Uzbek»; нет перевода — пусто. */
  note: string
  /** Черновик (≤ 3 строк колонки), у длинного — с «…» в конце. */
  reply: string
  /** Тусклый перевод черновика «= …» в 1–2 строки; не влез или нет — пусто. */
  trn: string
  /** Черновик не влез в 3 строки (или бэкенд так сказал): тап открывает «Показать целиком», а не отправляет. */
  long: boolean
  /** Входящее урезано: полный текст — в «Показать целиком». */
  cut: boolean
  /** Только с canvas (S2' на v4-сетке): входящее одной строкой для крупного жирного текста картинкой. */
  big?: {
    msgText: string
    /** Строк тела под картинку: 2…4 (остальное — «Отвечу:», черновик, сноска, перевод). */
    msgRows: number
    /** «Отвечу:» отдельной строкой; у карточки без отправки (календарь) пусто. */
    lead: string
    /** Черновик без «Отвечу:», в кавычках, ≤ 3 строк (у длинного — с «…»). */
    reply: string
  }
}

const lines = (text: string): string[] => wrapLines(text, CARD_LINE).map((l) => l.trimEnd())

/** Что видно на S2' без листания (glasses-ux-v3 §2): всё помещается в COLUMN_LINES строк. */
export function cardView(c: Card): CardView {
  const body = renderText(c)
  const draft = lines(
    recipientOf(c) !== null && c.actions.length < 2 ? copy.card.reply(body) : body,
  )
  const long = c.long === true || draft.length > REPLY_LINES
  const replyLines = draft.slice(0, REPLY_LINES)
  if (long) replyLines[replyLines.length - 1] += '…'
  const tr = c.reply_translation ? renderable(c.reply_translation).replace(/\s+/g, ' ') : ''
  const note = c.translation ? copy.card.translated.note(c.thread_lang ?? '') : ''
  const incoming = renderable(c.translation ?? (c.incoming || c.gist))
  // Суть уже называет отправителя: «Имя:» не повторяем, получатель и пометки фото/голоса остаются.
  const named = gistNamesSender(c)
  const who = whoOf(c, named)
  const msgAll = lines(who ? `${who}: ${incoming}` : incoming)
  // Перевод черновика не режем многоточием: 1–2 тусклые строки, а не влезает — он в «Показать целиком».
  let trn = tr ? lines(copy.card.translated.draft(tr)) : []
  const room = COLUMN_LINES - (note ? 1 : 0) - replyLines.length
  let trnCut = false
  // Входящее важнее перевода черновика: не влезает входящее целиком — перевод черновика уходит в «Целиком».
  if (trn.length > 0 && (trn.length > 2 || msgAll.length > room - trn.length)) {
    trn = []
    trnCut = true
  }
  const cap = Math.max(2, room - trn.length)
  let cut = msgAll.length > cap || trnCut
  const msg =
    msgAll.length > cap
      ? [...msgAll.slice(0, cap - 1), copy.card.moreLines(msgAll.length - cap + 1)]
      : msgAll
  let big: CardView['big']
  if (bigTextSupported()) {
    const lead = recipientOf(c) !== null && c.actions.length < 2 ? copy.card.replyLead : ''
    const bare = lines(lead ? copy.card.replyQuote(body) : body).slice(0, REPLY_LINES)
    if (long) bare[bare.length - 1] += '…'
    const free = (t: number): number =>
      COLUMN_LINES - (note ? 1 : 0) - (lead ? 1 : 0) - bare.length - t
    // Не осталось двух строк под входящее: перевод черновика уходит в «Показать целиком».
    if (trn.length > 0 && free(trn.length) < 2) {
      trn = []
      trnCut = true
    }
    const msgRows = Math.min(4, Math.max(2, free(trn.length)))
    const msgText = who ? `${who}: ${incoming}` : incoming
    const fit = fitRows(
      msgText,
      CARD_LINE,
      CARD_BIG.px,
      CARD_BIG.minPx,
      msgRows === 2 ? 2 : 3,
      boldWidth,
    )
    cut = fit.cut || trnCut
    big = { msgText, msgRows, lead, reply: bare.join('\n') }
  }
  return {
    msg: msg.join('\n'),
    note,
    reply: replyLines.join('\n'),
    trn: trn.join('\n'),
    long,
    cut,
    ...(big && { big }),
  }
}
