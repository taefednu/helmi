import { copy } from '../../copy'
import { fitPx, textPx } from '../../lib/budget'
import { now as clockNow } from '../../lib/clock'
import {
  actOf,
  actsOf,
  currentCard,
  fullOpen,
  hasActs,
  menuOpen,
  replyPageOf,
  visibleCards,
  type Act,
  type AppState,
} from '../../state/machine'
import {
  cardView,
  msgPages,
  readAt,
  readPages,
  recipientOf,
  renderText,
  replyShownPages,
  showCardPage,
  whoOf,
} from '../reply'
import { heroOf, nameOf } from './agent'
import {
  TONE,
  CANVAS,
  caps,
  COL,
  HERO,
  glyphLead,
  heroImage,
  heroLabel,
  menuRow,
  type ContainerSpec,
  type PageSpec,
} from './page'

function age(createdAt: string, now: Date): string {
  const t = Date.parse(createdAt)
  if (Number.isNaN(t)) return copy.card.age.unknown
  const min = Math.max(0, Math.floor((now.getTime() - t) / 60_000))
  if (min < 1) return copy.card.age.now
  if (min < 60) return copy.card.age.min(min)
  if (min < 1440) return copy.card.age.hour(Math.floor(min / 60))
  return copy.card.age.day(Math.floor(min / 1440))
}

export { recipientOf }

/** Полный текст, который уйдёт (не обрезается: spec-v2 §0.3). */
export const cardPreview = renderText

type Held = keyof typeof copy.card.held

/** Шапка S2' в одну строку колонки: не влезает — без «когда», потом имя агента режется «…»; номер «4/7» остаётся. */
function heroHeaderFit(
  hero: string,
  agent: string,
  when: string,
  pos: string,
  width: number = COL.w,
): string {
  const w = width - 2
  const full = copy.card.heroHeader(hero, agent, when, pos)
  if (textPx(caps(full)) <= w) return full
  const noAge = copy.card.heroHeader(hero, agent, '', pos)
  if (textPx(caps(noAge)) <= w) return noAge
  for (let px = textPx(agent) - 8; px > 0; px -= 8) {
    const cut = copy.card.heroHeader(hero, fitPx(agent, px), '', pos)
    if (textPx(caps(cut)) <= w) return cut
  }
  return copy.card.heroHeader(hero, '', '', pos)
}

/** Строка шрифта ≈ 27 px: контейнер на n строк = 27 n + 3 (при padding 4 в 30-px или 3 строках в 84-px симулятор рисует полосу прокрутки). */
const rows = (text: string): number => Math.max(1, text.split('\n').length)
const heightOf = (text: string): number => 27 * rows(text) + 3

/** Подпись пункта меню действий. «Отправить» у карточки без отправки (календарь) — «Сделать». */
const actLabel = (a: Act, send: boolean): string =>
  a === 'send' ? (send ? copy.card.act.send : copy.card.act.do) : copy.card.act[a]

/**
 * S2' (glasses-ux-v3 §1): персонаж 128×128 в x=12, y=12 с именем под ним; справа шапка «ПЕРСОНАЖ · агент · время»,
 * входящее (ярко) и тусклая сноска о переводе, черновик (акцент) и тусклый «= перевод»; внизу меню действий
 * с рамкой на выбранном. Высоты блоков по числу строк: пустых промежутков нет. Тап = главное действие,
 * двойной тап открывает меню (state/machine.ts actCard).
 */
function actScreen(s: AppState, now: Date): PageSpec {
  const card = currentCard(s)
  const v = card
    ? cardView(card)
    : { msg: '', note: '', reply: '', trn: '', long: false, cut: false }
  const own = s.agentId !== null && s.agentId !== 'inbox'
  const hero = heroOf(s, card)
  const acts = card ? actsOf(s, card) : []
  const labels = acts.map((a) => actLabel(a, card ? recipientOf(card) !== null : true))
  const at = menuOpen(s) ? actOf(s) : 0
  // «Ждёт тебя»: картинка слева от шапки (рядом с персонажем 2 картинки).
  const wait = glyphLead(40, 'waiting', { x: COL.x, y: 11 })
  const box = { ...COL, padding: 1, capture: false } as const
  const blocks: [string, string, number][] = [
    ['msg', v.msg, TONE.body],
    ['note', v.note, TONE.hint],
    ['reply', v.reply, TONE.draft],
    ['trn', v.trn, TONE.hint],
  ]
  let y = 36
  const stack: ContainerSpec[] = blocks
    .filter(([, text]) => text !== '')
    .map(([name, content, brightness], k) => {
      const c = { ...box, id: 2 + k, name, y, h: heightOf(content), content, brightness }
      y += c.h
      return c
    })
  return {
    menu: true,
    images: [heroImage(hero), ...(card ? wait.images : [])],
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        x: COL.x + wait.shift,
        w: COL.w - wait.shift,
        y: 6,
        h: 30,
        content: card
          ? wait.lead +
            heroHeaderFit(
              copy.characters[hero],
              own ? nameOf(s) : copy.card.title,
              age(card.created_at, now),
              copy.card.posShort(s.index + 1, visibleCards(s).length),
              COL.w - wait.shift,
            )
          : '',
        brightness: TONE.head,
      },
      ...stack,
      heroLabel(copy.characters[hero]),
      // Меню во всю ширину экрана (ux-v3 §1, эталон): в колонке 408 px четыре пункта не помещаются в одну строку.
      ...menuRow(labels, at, 244, HERO.x, CANVAS.w - HERO.x),
    ],
  }
}

/**
 * Карточка без меню действий и «Показать целиком»: постраничное чтение (входящее, потом ответ) со строкой
 * подсказки внизу. Так выглядят карточка дела, «пока был на паузе», несинхронная и уже не ждущая тапа,
 * а у обычной карточки — «Показать целиком».
 */
export function cardScreen(s: AppState, now: Date = clockNow()): PageSpec {
  const card = currentCard(s)
  if (card && hasActs(s) && !fullOpen(s)) return actScreen(s, now)
  const pages = card ? replyShownPages(card) : ['']
  const total = card ? readPages(card) : 1
  const at = card ? readAt(card, replyPageOf(s)) : { msg: 0, reply: 0 }
  // Карточка дела (тап по S7): шапка агента, без «n из m».
  const errand = s.errandItem !== null
  // Карточка кастомного агента (тап по плитке): в шапке его имя, Входящие без изменений.
  const own = errand || (s.agentId !== null && s.agentId !== 'inbox')
  // S15 «Пауза снята»: фраза (3), вопрос (4), две подсказки (1); без `who` и без листания.
  const catchUp = card?.source === 'catch_up' && !errand
  // Последняя карточка очереди: «Свайп — дальше» некуда вести.
  const lastCard = s.index + 1 >= visibleCards(s).length
  const hint = catchUp
    ? copy.card.catchUp.hint
    : card && card.status !== 'pending' && card.status in copy.card.held
      ? copy.card.held[card.status as Held]
      : at.msg + at.reply < total - 1
        ? copy.card.hintMore(at.msg + at.reply + 1, total)
        : hasActs(s)
          ? copy.card.hintFull
          : errand
            ? copy.card.hintErrand
            : card && recipientOf(card) === null
              ? lastCard
                ? copy.card.hintDoLast
                : copy.card.hintDo
              : lastCard
                ? copy.card.hintLast
                : copy.card.hint
  const box = { ...COL, padding: 1, capture: false } as const
  const hero = heroOf(s, card)
  // S15: замок слева от шапки — пауза снята.
  const lock = glyphLead(40, 'lock', { x: COL.x, y: 11 })
  const lockOn = catchUp && card !== undefined
  return {
    menu: !errand,
    images: [heroImage(hero), ...(lockOn ? lock.images : [])],
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        x: COL.x + (lockOn ? lock.shift : 0),
        y: 6,
        w: 304 - (lockOn ? lock.shift : 0),
        h: 30,
        content:
          (lockOn ? lock.lead : '') +
          (card ? (own ? nameOf(s) : copy.card.header(age(card.created_at, now))) : ''),
        brightness: TONE.head,
      },
      {
        ...box,
        id: 2,
        name: 'pos',
        x: 464,
        y: 6,
        w: 100,
        h: 30,
        content: card && !errand ? copy.card.pos(s.index + 1, visibleCards(s).length) : '',
        brightness: TONE.hint,
      },
      {
        ...box,
        id: 3,
        name: 'who',
        y: 36,
        h: 30,
        content: card && !catchUp ? whoOf(card) : '',
        brightness: TONE.body,
      },
      {
        ...box,
        id: 4,
        name: 'msg',
        y: 66,
        h: 84,
        content: catchUp ? (card?.gist ?? '') : card ? (msgPages(card)[at.msg] ?? '') : '',
        brightness: catchUp ? TONE.draft : TONE.body,
      },
      {
        ...box,
        id: 5,
        name: 'reply',
        y: 150,
        h: 84,
        content: catchUp ? copy.card.catchUp.act : showCardPage(pages[at.reply] ?? ''),
        brightness: catchUp ? TONE.body : TONE.draft,
      },
      heroLabel(copy.characters[hero]),
      {
        ...box,
        id: 6,
        name: 'hint',
        x: COL.x,
        y: 240,
        w: COL.w,
        h: 30,
        content: hint,
        capture: true,
        brightness: TONE.hint,
      },
    ],
  }
}
