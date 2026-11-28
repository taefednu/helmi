import { copy } from '../../copy'
import type { Card } from '../../api/types'
import { overflows } from '../fit'
import { CARD_BIG } from '../../lib/bigtext'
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
import { heroLabelOf, heroOf, nameOf } from './agent'
import { COLS, GRID, HEAD_WITH_POS, heroPage, type Block } from './layout'
import { bigLead } from './lead'
import { TONE, COL, heroImage, heroLabel, menuRow, type ContainerSpec, type PageSpec } from './page'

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
  if (textPx(full) <= w) return full
  const noAge = copy.card.heroHeader(hero, agent, '', pos)
  if (textPx(noAge) <= w) return noAge
  for (let px = textPx(agent) - 8; px > 0; px -= 8) {
    const cut = copy.card.heroHeader(hero, fitPx(agent, px), '', pos)
    if (textPx(cut) <= w) return cut
  }
  return copy.card.heroHeader(hero, '', '', pos)
}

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
  const header = card
    ? heroHeaderFit(
        '',
        own ? nameOf(s) : copy.card.title,
        age(card.created_at, now),
        '',
        HEAD_WITH_POS - 2 * GRID.pad + 2,
      )
    : ''
  const pos = card ? copy.card.posShort(s.index + 1, visibleCards(s).length) : ''
  const big = v.big
  const blocks: Block[] = big
    ? // v4 (refs/v4/card.png): входящее крупно-жирно картинкой, «Отвечу:» тусклым, черновик в кавычках.
      [
        {
          name: 'msg',
          content: big.msgText,
          tone: TONE.body,
          rows: big.msgRows,
          big: { ...CARD_BIG, maxLines: big.msgRows === 2 ? 2 : 3 },
        },
        { name: 'note', content: v.note, tone: TONE.hint },
        { name: 'lead', content: big.lead, tone: TONE.dim },
        { name: 'reply', content: big.reply, tone: TONE.draft },
        { name: 'trn', content: v.trn, tone: TONE.hint },
      ].filter((b) => b.content !== '')
    : (
        [
          ['msg', v.msg, TONE.body],
          ['note', v.note, TONE.hint],
          ['reply', v.reply, TONE.draft],
          ['trn', v.trn, TONE.hint],
        ] as const
      )
        .filter(([, content]) => content !== '')
        .map(([name, content, tone]) => ({ name, content, tone }))
  // Широкий зазор между пунктами (как на эталоне), если все помещаются в строку; иначе обычный.
  const row = (gap?: string): ContainerSpec[] =>
    menuRow(labels, at, GRID.foot.y, COLS.full.x, COLS.full.x + COLS.full.w, gap)
  const wide = row(copy.card.gapWide)
  const menu = wide.some(overflows) ? row() : wide
  // Меню во всю ширину экрана (ux-v3 §1): в колонке 408 px четыре пункта не помещаются в одну строку.
  return heroPage(
    {
      head: header,
      nowMs: s.nowMs,
      noClock: true,
      pos,
      hero: { image: heroImage(hero), label: heroLabelOf(s, card) },
    },
    {
      blocks,
      menu,
      platformMenu: true,
    },
  )
}

/**
 * S15 «Пауза снята» (v4): персонаж слева, шапка «Входящие · возраст» и «n/m»; фраза про пропущенное (3) с замком,
 * вопрос «Разобрать?» крупно картинкой (одна на показ), подсказка внизу. Без `who` и без листания.
 */
function catchUpScreen(s: AppState, card: Card, hint: string, now: Date): PageSpec {
  const hero = heroOf(s, card)
  const lead = bigLead(copy.card.catchUp.act, 32, { minPx: 24, rows: 2 })
  return heroPage(
    {
      head: copy.card.header(age(card.created_at, now)),
      nowMs: s.nowMs,
      noClock: true,
      pos: copy.card.posShort(s.index + 1, visibleCards(s).length),
      hero: { image: heroImage(hero), label: heroLabelOf(s, card) },
    },
    {
      blocks: [
        { name: 'msg', content: card.gist, tone: TONE.draft, glyph: 'lock' },
        lead ?? { name: 'reply', content: copy.card.catchUp.act, tone: TONE.body, rows: 1 },
      ],
      hint,
      platformMenu: true,
    },
  )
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
  if (catchUp && card) return catchUpScreen(s, card, hint, now)
  const box = { ...COL, padding: 1, capture: false } as const
  const hero = heroOf(s, card)
  return {
    menu: !errand,
    images: [heroImage(hero)],
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        x: COL.x,
        y: 6,
        w: 304,
        h: 30,
        content: card ? (own ? nameOf(s) : copy.card.header(age(card.created_at, now))) : '',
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
        content: card ? whoOf(card) : '',
        brightness: TONE.body,
      },
      {
        ...box,
        id: 4,
        name: 'msg',
        y: 66,
        h: 84,
        content: card ? (msgPages(card)[at.msg] ?? '') : '',
        brightness: TONE.body,
      },
      {
        ...box,
        id: 5,
        name: 'reply',
        y: 150,
        h: 84,
        content: showCardPage(pages[at.reply] ?? ''),
        brightness: TONE.draft,
      },
      heroLabel(heroLabelOf(s, card)),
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
