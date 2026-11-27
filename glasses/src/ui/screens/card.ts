import type { Card } from '../../api/types'
import { copy } from '../../copy'
import { now as clockNow } from '../../lib/clock'
import {
  actOf,
  currentCard,
  hasActs,
  replyDone,
  replyPageOf,
  visibleCards,
  type AppState,
} from '../../state/machine'
import { characterOf } from '../characters'
import { msgPages, readAt, readPages, renderText, replyShownPages, showCardPage } from '../reply'
import { nameOf } from './agent'
import type { PageSpec } from './page'

function age(createdAt: string, now: Date): string {
  const t = Date.parse(createdAt)
  if (Number.isNaN(t)) return copy.card.age.unknown
  const min = Math.max(0, Math.floor((now.getTime() - t) / 60_000))
  if (min < 1) return copy.card.age.now
  if (min < 60) return copy.card.age.min(min)
  if (min < 1440) return copy.card.age.hour(Math.floor(min / 60))
  return copy.card.age.day(Math.floor(min / 1440))
}

/** Получатель: чат первого действия tg.send_*; без него (календарь) null. */
export function recipientOf(c: Card): string | null {
  for (const a of c.actions)
    if (a.kind === 'tg.send_message' || a.kind === 'tg.send_link') return a.chat_title
  return null
}

/** Полный текст, который уйдёт (не обрезается: spec-v2 §0.3). */
export const cardPreview = renderText

type Held = keyof typeof copy.card.held

/** Строка `who`: отправитель, получатель (если другой) и пометка фото. */
const whoLine = (c: Card): string =>
  copy.card.who(c.from, recipientOf(c), c.has_photo === true, c.has_voice === true)

/**
 * S2 (glasses-ux-v2): icon, hdr, pos, who, msg, reply, hint. Строки `prop` нет: у составной карточки
 * глаголы стоят в строках ответа («reply: …»), у календарной — в подсказке «Tap — do».
 * Чтение идёт шагами: сначала листается `msg`, потом `reply`; тап отправляет после последнего.
 */
export function cardScreen(s: AppState, now: Date = clockNow()): PageSpec {
  const card = currentCard(s)
  const pages = card ? replyShownPages(card) : ['']
  const total = card ? readPages(card) : 1
  const at = card ? readAt(card, replyPageOf(s)) : { msg: 0, reply: 0 }
  // Карточка дела (тап по S7): шапка агента, без «n из m» и без «Свайп — дальше».
  const errand = s.errandItem !== null
  // Карточка кастомного агента (тап по плитке): в шапке его иконка и имя, Входящие без изменений.
  const own = errand || (s.agentId !== null && s.agentId !== 'inbox')
  // S15 «Пауза снята»: фраза (3), вопрос ▶ в рамке (4), две подсказки (1); без `who` и без листания.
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
          ? copy.card.hintAct
          : errand
            ? copy.card.hintErrand
            : card && recipientOf(card) === null
              ? lastCard
                ? copy.card.hintDoLast
                : copy.card.hintDo
              : lastCard
                ? copy.card.hintLast
                : copy.card.hint
  // Строка шрифта ≈ 27 px: при padding 4 в 30-px (или 3 строки в 84-px) контейнере симулятор рисует полосу прокрутки.
  const box = { padding: 1, capture: false } as const
  // Колонка текста правее персонажа 128×128 (S2'); раскладка постоянна для любой страницы и любого пункта меню:
  // смена текста/выбора — только textContainerUpgrade, картинка не пересылается (F31-4).
  const col = { x: 140, w: 436 } as const
  const agent = s.agentId ?? 'inbox'
  const tile = s.agents.find((a) => a.id === agent) ?? { id: agent, icon_key: 'generic' }
  return {
    menu: !errand,
    images: [
      {
        id: 7,
        name: 'char',
        x: 4,
        y: 32,
        w: 128,
        h: 128,
        character: { name: characterOf(tile), frame: 'idle', size: 128 },
        tone: 'bright',
      },
    ],
    containers: [
      {
        ...box,
        ...col,
        id: 1,
        name: 'hdr',
        y: 0,
        w: 304,
        h: 30,
        content: card ? (own ? nameOf(s) : copy.card.header(age(card.created_at, now))) : '',
        brightness: 2,
      },
      {
        ...box,
        id: 2,
        name: 'pos',
        x: 448,
        y: 0,
        w: 128,
        h: 30,
        content: card && !errand ? copy.card.pos(s.index + 1, visibleCards(s).length) : '',
        brightness: 1,
      },
      {
        ...box,
        ...col,
        id: 3,
        name: 'who',
        y: 30,
        h: 30,
        content: card && !catchUp ? whoLine(card) : '',
        brightness: 4,
      },
      {
        ...box,
        ...col,
        id: 4,
        name: 'msg',
        y: 60,
        h: 84,
        content: catchUp ? (card?.gist ?? '') : card ? (msgPages(card)[at.msg] ?? '') : '',
        brightness: 3,
      },
      {
        ...box,
        ...col,
        id: 5,
        name: 'reply',
        y: 144,
        h: 84,
        content: catchUp ? copy.card.catchUp.act : showCardPage(pages[at.reply] ?? ''),
        brightness: 4,
      },
      {
        ...box,
        id: 8,
        name: 'acts',
        x: 0,
        y: 228,
        w: 576,
        h: 30,
        // ▶ — только когда ответ прочитан до конца: до этого тап листает, а не действует.
        content:
          card && hasActs(s)
            ? copy.card.actRow(replyDone(s) ? actOf(s) : null, recipientOf(card) !== null)
            : '',
        brightness: 4,
      },
      {
        ...box,
        id: 6,
        name: 'hint',
        x: 0,
        y: 258,
        w: 576,
        h: 30,
        content: hint,
        capture: true,
        brightness: 1,
      },
    ],
  }
}
