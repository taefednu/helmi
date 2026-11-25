import type { Card } from '../../api/types'
import { copy } from '../../copy'
import { BUDGET, fit } from '../../lib/budget'
import { now as clockNow } from '../../lib/clock'
import { currentCard, replyPageOf, visibleCards, type AppState } from '../../state/machine'
import { renderText, replyPages, showPage } from '../reply'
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

function proposalOf(c: Card): string {
  return c.actions.length < 2
    ? c.proposal
    : copy.card.composite(c.actions.map((a) => copy.card.kind[a.kind]))
}

/** `1/3 · To: Amal · 2m`; карточка без отправки в чат (календарь) показывает отправителя. */
function meta(s: AppState, card: Card, now: Date): string {
  const pos = s.index + 1
  const total = visibleCards(s).length
  const to = recipientOf(card)
  return to === null
    ? copy.card.meta(pos, total, card.from, age(card.created_at, now))
    : copy.card.metaTo(pos, total, to, age(card.created_at, now))
}

/** Суть; у карточки с фото в начале `[photo]`, общий бюджет `BUDGET.gist` сохраняется. */
function gistLine(card: Card): string {
  const mark = card.has_photo === true ? copy.card.photo : ''
  return mark + fit(card.gist, BUDGET.gist - mark.length)
}

type Held = keyof typeof copy.card.held

export function cardScreen(s: AppState, now: Date = clockNow()): PageSpec {
  const card = currentCard(s)
  const pages = card ? replyPages(card) : ['']
  const page = card ? replyPageOf(s) : 0
  const hint =
    card && card.status !== 'pending' && card.status in copy.card.held
      ? copy.card.held[card.status as Held]
      : page < pages.length - 1
        ? copy.card.hintMore(page + 1, pages.length)
        : card && recipientOf(card) === null
          ? copy.card.hintDo
          : copy.card.hint
  const box = { padding: 4, capture: false } as const
  return {
    menu: true,
    containers: [
      {
        ...box,
        id: 1,
        name: 'meta',
        x: 0,
        y: 0,
        w: 576,
        h: 36,
        content: card ? meta(s, card, now) : '',
        brightness: 2,
      },
      {
        ...box,
        id: 2,
        name: 'gist',
        x: 0,
        y: 36,
        w: 576,
        h: 64,
        content: card ? gistLine(card) : '',
        brightness: 3,
      },
      {
        ...box,
        id: 3,
        name: 'prop',
        x: 0,
        y: 104,
        w: 576,
        h: 36,
        content: card ? copy.card.proposal(proposalOf(card)) : '',
        brightness: 4,
      },
      {
        ...box,
        id: 4,
        name: 'prev',
        x: 0,
        y: 140,
        w: 576,
        h: 104,
        content: showPage(pages[page] ?? ''),
        brightness: 4,
        padding: 8,
        borderWidth: 1,
        borderRadius: 6,
      },
      {
        ...box,
        id: 5,
        name: 'hint',
        x: 0,
        y: 252,
        w: 576,
        h: 36,
        content: hint,
        capture: true,
        brightness: 1,
      },
    ],
  }
}
