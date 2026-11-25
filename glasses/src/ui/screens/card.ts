import type { Action, Card } from '../../api/types'
import { copy } from '../../copy'
import { BUDGET, fit, lines } from '../../lib/budget'
import { now as clockNow } from '../../lib/clock'
import { currentCard, visibleCards, type AppState } from '../../state/machine'
import type { PageSpec } from './page'

/** Символов в строке `prev` (ширина 576 px, шрифт не моноширинный: запас). */
const PREVIEW_LINE = 46
const PREVIEW_LINES = 3

function age(createdAt: string, now: Date): string {
  const t = Date.parse(createdAt)
  if (Number.isNaN(t)) return copy.card.age.unknown
  const min = Math.max(0, Math.floor((now.getTime() - t) / 60_000))
  if (min < 1) return copy.card.age.now
  if (min < 60) return copy.card.age.min(min)
  if (min < 1440) return copy.card.age.hour(Math.floor(min / 60))
  return copy.card.age.day(Math.floor(min / 1440))
}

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

/** Получатель: чат первого действия tg.send_*; без него (календарь) null. */
export function recipientOf(c: Card): string | null {
  for (const a of c.actions)
    if (a.kind === 'tg.send_message' || a.kind === 'tg.send_link') return a.chat_title
  return null
}

/** Точный текст, который уйдёт (preview, у составной — по строке на действие). */
export const cardPreview = (c: Card): string => proposalAndPreview(c).preview

function proposalAndPreview(c: Card): { proposal: string; preview: string } {
  if (c.actions.length < 2) return { proposal: c.proposal, preview: fit(c.preview, BUDGET.preview) }
  return {
    proposal: copy.card.composite(c.actions.map((a) => copy.card.kind[a.kind])),
    preview: lines(
      c.actions.map((a) => copy.card.actionLine(copy.card.kind[a.kind], bodyOf(a))).join('\n'),
      PREVIEW_LINES,
      PREVIEW_LINE,
    ),
  }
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
  const shown = card ? proposalAndPreview(card) : { proposal: '', preview: '' }
  const hint =
    card && card.status !== 'pending' && card.status in copy.card.held
      ? copy.card.held[card.status as Held]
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
        content: card ? copy.card.proposal(shown.proposal) : '',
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
        content: shown.preview,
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
