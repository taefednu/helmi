import { z } from 'zod'
import { Card, PHOTO_UNAVAILABLE, SPLIT_UNAVAILABLE, Status } from '../api/types'
import type { Card as CardT, Item as ItemT, Status as StatusT } from '../api/types'
import {
  APPROVE_GUARD_MS,
  EXIT_GUARD_MS,
  MENU_BACKGROUND_GRACE_MS,
  TIMERS,
  UNDO_RESERVE_MS,
  config,
} from '../config'
import { copy } from '../copy'
import { SEND_LINES, readPages, replyPages } from '../ui/reply'
import type { AppEvent, Effect, MenuAction } from './events'

/**
 * Чистый редьюсер экранов очков. Без SDK, таймеров и строк для пользователя:
 * экраны рисуются из AppState, эффекты исполняет main.ts.
 *
 * Решения, которых нет в документах (все проверены тестами):
 * - `tick.elapsedMs` = время с ПРЕДЫДУЩЕГО tick (дельта); машина копит `screenMs` на экран.
 * - Свайп вверх = предыдущая карточка, вниз = следующая; на краях clamp (без кольца).
 * - Запись, начатая long press, кончается на long_release; начатая из меню (отпускать нечем) —
 *   на tap. Таймаут записи отправляет запись как отпускание, а не отменяет.
 * - Тап на CARD = approve → экран SENDING (окно отмены, сервер держит карточку approved):
 *   тап/двойной тап там = undo, пока окно открыто. Дальше card.done/card.failed, как раньше.
 * - Прерывают экран только card.done/card.failed (с idle, card, thinking, done, failed),
 *   card.thinking (только с idle) и первая готовая карточка из THINKING.
 *   LISTENING, OFFLINE и PAIRING события лишь обновляют данные.
 */

const STEPS_SHOWN = 3

export type Screen =
  | 'pairing'
  | 'idle'
  | 'card'
  | 'sending'
  | 'listening'
  | 'thinking'
  | 'done'
  | 'failed'
  | 'offline'
  | 'agent' // S6: список дел агента
  | 'item' // S7: дело

export interface Listening {
  via: 'hold' | 'menu'
  purpose: 'command' | 'edit'
  returnTo: 'idle' | 'card'
}

export interface AppState {
  screen: Screen
  /** Мс на текущем экране (копится из tick, сбрасывается при смене экрана). */
  screenMs: number
  /** Часы плагина (lib/clock) на момент последнего события; ставит app.dispatch, редьюсер сам времени не читает. */
  nowMs: number
  /** Мс с тапа на главном экране; меньше TIMERS.idlePeekMs → показаны подсказки и статусы. */
  peekMs: number
  queue: CardT[]
  /** id карточек из снимка: только показ, пока сервер (hello/queue) не подтвердил очередь. */
  unsynced: string[]
  /** Заглушка до hello: integrations 'down' = «не подтверждено». */
  status: StatusT
  token: string | null
  /** Текущая карточка и её позиция среди visibleCards(state). */
  cardId: string | null
  index: number
  /** Страница длинного ответа: `replyPage` действует, пока `replyKey` совпадает с replyKeyOf(карточки). */
  replyKey: string
  replyPage: number
  /** Последние шаги агента (до 3) и флаг «Still working». */
  steps: string[]
  thinkingFor: string | null
  /** THINKING после голосовой правки thinkingFor: уйти можно только по card.update этой карточки. */
  thinkingEdit: boolean
  slow: boolean
  /** SENDING: мс до конца окна отмены (от undo_ms карточки, считаем по tick); null — сервер ещё не прислал. */
  undoLeftMs: number | null
  /** SENDING: undo отправлен, ждём pending (v+1) от сервера; жесты не действуют. */
  undoing: boolean
  /** Мс, сколько текущая карточка стоит на экране без изменений не по жесту (защита от случайного тапа). */
  guardMs: number
  /** Мс с ухода на IDLE с карточки/SENDING/DONE/FAILED; меньше EXIT_GUARD_MS → двойной тап на IDLE не закрывает плагин. */
  exitGuardMs: number
  /** Мс с последнего клика по меню (tick). Симулятор шлёт FOREGROUND_EXIT сразу после клика. */
  menuMs: number
  listening: Listening | null
  level: number
  doneSummary: string[]
  failureText: string
  /** Куда вернуться после DONE/FAILED: 'card' = к карточкам. */
  resume: Screen | null
  offlinePrev: Screen | null
  pairing: { code: string | null; url: string | null }
  /** Дела агентов (S6/S7). Пока только из моков (событие `items`), на проводе с CP2. */
  items: ItemT[]
  /** Агент, чей список открыт на S6/S7. */
  agentId: string | null
  /** Курсор в agentItems(state): S6 — выбранное дело, S7 — открытое. */
  itemIndex: number
  /** S7: тап по действию уже был. В моках ничего не отправляется — экран только говорит об этом. */
  acted: boolean
}

export function initialState(screen: 'idle' | 'pairing' = 'idle'): AppState {
  return {
    screen,
    screenMs: 0,
    nowMs: config.demoNow.getTime(),
    peekMs: TIMERS.idlePeekMs,
    queue: [],
    unsynced: [],
    status: {
      agent: 'live',
      mode: 'mock',
      waiting: 0,
      done_today: 0,
      incoming: 0,
      integrations: { telegram: 'down', calendar: 'down', stt: 'down' },
    },
    token: null,
    cardId: null,
    index: 0,
    replyKey: '',
    replyPage: 0,
    steps: [],
    thinkingFor: null,
    thinkingEdit: false,
    slow: false,
    undoLeftMs: null,
    undoing: false,
    guardMs: APPROVE_GUARD_MS,
    exitGuardMs: EXIT_GUARD_MS,
    menuMs: MENU_BACKGROUND_GRACE_MS,
    listening: null,
    level: 0,
    doneSummary: [],
    failureText: '',
    resume: null,
    offlinePrev: null,
    pairing: { code: null, url: null },
    items: [],
    agentId: null,
    itemIndex: 0,
    acted: false,
  }
}

// --- дела агента (S6/S7) ---

/** Порядок в списке: сначала то, где нужен ты, потом ожидание, в конце сделанное. */
const ITEM_RANK: Record<ItemT['state'], number> = {
  needs_you: 0,
  failed: 1,
  waiting: 2,
  working: 2,
  done: 3,
}

/** Дела открытого агента; внутри одного ранга порядок исходный (sort устойчив). */
export function agentItems(s: AppState): ItemT[] {
  return s.items
    .filter((i) => i.agent_id === s.agentId)
    .sort((a, b) => ITEM_RANK[a.state] - ITEM_RANK[b.state])
}

export const currentItem = (s: AppState): ItemT | undefined => agentItems(s)[s.itemIndex]

// --- производные данные для экранов ---

const isHeld = (c: CardT): boolean =>
  c.status === 'approved' || c.status === 'executing' || c.status === 'expired'

/** Карточки для просмотра: pending + текущая, если она в approved/executing/expired. */
export function visibleCards(s: AppState): CardT[] {
  return s.queue.filter((c) => c.status === 'pending' || (c.id === s.cardId && isHeld(c)))
}

export const replyKeyOf = (c: CardT): string =>
  JSON.stringify([c.id, c.version, c.preview, c.incoming ?? null, c.actions])

/** Страница ответа текущей карточки (0 у новой версии/текста). */
export function replyPageOf(s: AppState): number {
  const c = currentCard(s)
  return c && s.replyKey === replyKeyOf(c) ? s.replyPage : 0
}

/** Ответ показан до конца (последняя страница): только тогда тап отправляет. */
export function replyDone(s: AppState): boolean {
  const c = currentCard(s)
  return !c || replyPageOf(s) >= readPages(c) - 1
}

const turn = (s: AppState, card: CardT, page: number): AppState => ({
  ...s,
  replyKey: replyKeyOf(card),
  replyPage: page,
})

/** «Show photo to AI» есть в меню только на CARD у ожидающей карточки с фото из подтверждённой очереди. */
export function canLook(s: AppState): boolean {
  const c = currentCard(s)
  return (
    s.screen === 'card' &&
    c?.status === 'pending' &&
    c.has_photo === true &&
    !s.unsynced.includes(c.id)
  )
}

/** «Split» есть в меню только на CARD у ожидающей карточки из ≥ 2 сообщений из подтверждённой очереди. */
export function canSplit(s: AppState): boolean {
  const c = currentCard(s)
  return (
    s.screen === 'card' &&
    c?.status === 'pending' &&
    (c.parts ?? 1) >= 2 &&
    !s.unsynced.includes(c.id)
  )
}

export function currentCard(s: AppState): CardT | undefined {
  return s.cardId === null ? undefined : visibleCards(s).find((c) => c.id === s.cardId)
}

/** Счётчик «N waiting» считается по очереди, а не по status.waiting: так не бывает рассинхрона. */
export function waitingCount(s: AppState): number {
  return s.queue.filter((c) => c.status === 'pending').length
}

const Snapshot = z.object({
  queue: z.array(Card),
  status: Status.optional(),
  token: z.string().nullable().optional(),
})

const isKept = (c: CardT): boolean =>
  c.status === 'pending' || c.status === 'approved' || c.status === 'executing'

/** Что main.ts кладёт в localStorage по эффекту persist. */
export function snapshotOf(s: AppState): { queue: CardT[]; status: StatusT; token: string | null } {
  // approved/executing тоже: после рестарта hello.recent покажет их итог только для карточек из очереди.
  // incoming — сырой текст переписки: на диск не пишем (приватность, INV-5).
  const queue = s.queue.filter(isKept).map((c) => {
    const r = { ...c }
    delete r.incoming
    return r
  })
  return { queue, status: s.status, token: s.token }
}

// --- очередь ---

const time = (c: CardT): number => {
  const n = Date.parse(c.created_at)
  return Number.isNaN(n) ? Infinity : n
}

/** Убирает дубли id (побеждает последняя версия) и сортирует по created_at. */
function normalize(cards: CardT[]): CardT[] {
  const byId = new Map<string, CardT>()
  for (const c of cards) byId.set(c.id, c)
  return [...byId.values()].sort((a, b) => {
    const ta = time(a)
    const tb = time(b)
    return ta < tb ? -1 : ta > tb ? 1 : 0
  })
}

const setStatus = (queue: CardT[], id: string, status: CardT['status']): CardT[] =>
  queue.map((c) => (c.id === id ? { ...c, status } : c))

// --- переходы ---

function go(s: AppState, screen: Screen): AppState {
  const fromWork =
    s.screen === 'card' ||
    s.screen === 'sending' ||
    s.screen === 'done' ||
    s.screen === 'failed' ||
    s.screen === 'agent' ||
    s.screen === 'item'
  return {
    ...s,
    screen,
    exitGuardMs: screen === 'idle' && fromWork ? 0 : s.exitGuardMs,
    screenMs: 0,
    slow: false,
    undoing: false,
    level: 0,
    listening: screen === 'listening' ? s.listening : null,
  }
}

/** Убирает текущую карточку из показа: следующая на её месте, иначе IDLE. */
function dropCurrent(s: AppState): AppState {
  const others = visibleCards(s).filter((c) => c.id !== s.cardId)
  const next = others[Math.min(s.index, others.length - 1)]
  return next ? { ...s, cardId: next.id } : { ...go(s, 'idle'), cardId: null, index: 0 }
}

/** Приводит cardId/index в порядок после любого изменения очереди. */
function settle(s: AppState): AppState {
  // SENDING живёт, пока сервер держит карточку (approved/executing); иначе (undo, рестарт → pending) назад.
  if (s.screen === 'sending') {
    const c = s.queue.find((x) => x.id === s.cardId)
    if (c?.status !== 'approved' && c?.status !== 'executing') return settle(go(s, 'card'))
  }
  const v = visibleCards(s)
  const at = v.findIndex((c) => c.id === s.cardId)
  if (at >= 0) return s.index === at ? s : { ...s, index: at }
  const onCard = s.screen === 'card' || s.offlinePrev === 'card' || s.listening?.returnTo === 'card'
  if (!onCard) return s
  const next = v[Math.min(s.index, v.length - 1)]
  if (next) return { ...s, cardId: next.id, index: Math.min(s.index, v.length - 1) }
  return {
    ...s,
    cardId: null,
    index: 0,
    screen: s.screen === 'card' ? 'idle' : s.screen,
    offlinePrev: s.offlinePrev === 'card' ? 'idle' : s.offlinePrev,
    listening:
      s.listening?.returnTo === 'card' ? { ...s.listening, returnTo: 'idle' } : s.listening,
  }
}

/** Конец DONE/FAILED: к карточкам, если пришли оттуда; иначе THINKING (если ждём) или IDLE. */
function leaveTransient(s: AppState): AppState {
  const v = visibleCards(s)
  if (s.resume === 'card' && v.length > 0) {
    const keep = v.find((c) => c.id === s.cardId)
    const next = keep ?? v[Math.min(s.index, v.length - 1)]
    if (next) return { ...go(s, 'card'), cardId: next.id, resume: null }
  }
  // Таймер THINKING после возврата идёт заново; потолок обеспечивает thinkingTimeoutMs.
  if (s.resume === 'thinking' || s.thinkingFor !== null)
    return { ...go(s, 'thinking'), steps: [], resume: null }
  return { ...go(s, 'idle'), resume: null }
}

function startListening(
  s: AppState,
  purpose: 'command' | 'edit',
  via: 'hold' | 'menu',
  fx: Effect[],
): AppState {
  const returnTo = s.screen === 'card' ? 'card' : 'idle'
  fx.push(
    purpose === 'edit' && s.cardId !== null
      ? { kind: 'mic', on: true, purpose, cardId: s.cardId }
      : { kind: 'mic', on: true, purpose },
  )
  return {
    ...go({ ...s, listening: { via, purpose, returnTo } }, 'listening'),
    listening: { via, purpose, returnTo },
  }
}

function stopListening(s: AppState, fx: Effect[]): AppState {
  fx.push({ kind: 'mic', on: false })
  const edit = s.listening?.purpose === 'edit'
  return {
    ...go(s, 'thinking'),
    steps: [],
    thinkingFor: edit ? s.cardId : null,
    thinkingEdit: edit,
  }
}

function gesture(
  s: AppState,
  g: Extract<AppEvent, { kind: 'gesture' }>['gesture'],
  fx: Effect[],
): AppState {
  switch (s.screen) {
    case 'idle': {
      if (g === 'tap') {
        const first = s.queue.find((c) => c.status === 'pending')
        // Очередь пуста: тап на главном экране показывает подсказки и статусы на время.
        return first ? { ...go(s, 'card'), cardId: first.id } : { ...s, peekMs: 0 }
      }
      if (g === 'double_tap') {
        // Двойной тап «пропустить» только что привёл сюда: второй не должен закрыть плагин.
        if (s.exitGuardMs < EXIT_GUARD_MS) return s
        fx.push({ kind: 'shutdown' })
        return s
      }
      if (g === 'long_press') return startListening(s, 'command', 'hold', fx)
      return s
    }
    case 'card': {
      const card = currentCard(s)
      if (card && s.unsynced.includes(card.id)) {
        // Снимок не доказывает, что карточка ещё ждёт: решение — только после hello/queue.
        if (g === 'double_tap') return dropCurrent(s)
        if (g === 'tap' || g === 'long_press') return s
      }
      if (g === 'tap') {
        if (card?.status !== 'pending' || s.guardMs < APPROVE_GUARD_MS) return s
        // Ответ не показан до конца: тап листает, а не отправляет (spec-v2 §0.3).
        if (!replyDone(s)) return turn(s, card, replyPageOf(s) + 1)
        fx.push({ kind: 'decide', cardId: card.id, decision: 'approve', version: card.version })
        // «Пока был на паузе»: ничего не отправляется, окна отмены нет — карточка просто уходит.
        if (card.source === 'catch_up')
          return dropCurrent({ ...s, queue: setStatus(s.queue, card.id, 'skipped') })
        return {
          ...turn(go(s, 'sending'), card, 0),
          queue: setStatus(s.queue, card.id, 'approved'),
          undoLeftMs: null,
        }
      }
      if (g === 'double_tap') {
        if (card?.status === 'pending') {
          fx.push({ kind: 'decide', cardId: card.id, decision: 'skip', version: card.version })
          return dropCurrent({ ...s, queue: setStatus(s.queue, card.id, 'skipped') })
        }
        return dropCurrent(s)
      }
      if (g === 'swipe_up' || g === 'swipe_down') {
        // Сначала листаем ответ; на краю страниц свайп — к соседней карточке, как раньше.
        const at = replyPageOf(s)
        if (card && g === 'swipe_down' && !replyDone(s)) return turn(s, card, at + 1)
        if (card && g === 'swipe_up' && at > 0) return turn(s, card, at - 1)
        const v = visibleCards(s)
        const to = Math.max(0, Math.min(v.length - 1, s.index + (g === 'swipe_up' ? -1 : 1)))
        const next = v[to]
        return next && to !== s.index ? { ...s, cardId: next.id, index: to } : s
      }
      if (g === 'long_press' && card?.status === 'pending')
        return startListening(s, 'edit', 'hold', fx)
      return s
    }
    case 'sending': {
      const card = currentCard(s)
      // Отмена — только пока окно открыто с запасом на сеть (сервер считает окно с момента approve,
      // а undo_ms доходит позже) и пока undo ещё не отправлен.
      // Свайп листает длинный ответ (ничего не режем, spec-v2 §0.3); тап — по-прежнему отмена.
      if (card && (g === 'swipe_up' || g === 'swipe_down')) {
        const last = replyPages(card, SEND_LINES).length - 1
        const at = replyPageOf(s)
        return turn(s, card, Math.max(0, Math.min(last, at + (g === 'swipe_down' ? 1 : -1))))
      }
      if ((g !== 'tap' && g !== 'double_tap') || card?.status !== 'approved' || s.undoing) return s
      if (s.undoLeftMs !== null && s.undoLeftMs <= UNDO_RESERVE_MS) return s
      fx.push({ kind: 'decide', cardId: card.id, decision: 'undo', version: card.version })
      // Без оптимистичного возврата: на CARD уходим только по pending (v+1) от сервера.
      return { ...s, undoing: true }
    }
    case 'listening': {
      if (g === 'long_release' && s.listening?.via === 'hold') return stopListening(s, fx)
      if (g === 'tap' && s.listening?.via === 'menu') return stopListening(s, fx)
      if (g === 'double_tap') {
        fx.push({ kind: 'mic_cancel' })
        return go(s, s.listening?.returnTo ?? 'idle')
      }
      return s
    }
    case 'thinking':
      return g === 'double_tap' ? { ...go(s, 'idle'), thinkingFor: null } : s
    case 'agent': {
      if (g === 'double_tap') return { ...go(s, 'idle'), agentId: null, itemIndex: 0 }
      if (g === 'tap') return currentItem(s) ? { ...go(s, 'item'), acted: false } : s
      if (g === 'swipe_up' || g === 'swipe_down') {
        const last = Math.max(0, agentItems(s).length - 1)
        return {
          ...s,
          itemIndex: Math.max(0, Math.min(last, s.itemIndex + (g === 'swipe_up' ? -1 : 1))),
        }
      }
      return s
    }
    case 'item': {
      if (g === 'double_tap') return go(s, 'agent')
      // Моки: исполнителя нет, эффектов нет. Тап только запоминается, экран сообщает, что ничего не ушло.
      if (g === 'tap') return currentItem(s) ? { ...s, acted: true } : s
      return s
    }
    case 'done':
    case 'failed':
      return g === 'double_tap' ? leaveTransient(s) : s
    case 'pairing':
    case 'offline':
      // Плагин должен закрываться всегда. На OFFLINE закрываем при любом возврате:
      // иначе в live без бэкенда выхода нет (ценой случайного выхода при ожидании сети).
      if (g === 'double_tap') fx.push({ kind: 'shutdown' })
      return s
  }
}

function menu(s: AppState, action: MenuAction, fx: Effect[]): AppState {
  switch (action) {
    case 'command':
      // Из меню отпускать нечем: запись кончается тапом (via: 'menu').
      return s.screen === 'idle' || s.screen === 'card'
        ? startListening(s, 'command', 'menu', fx)
        : s
    case 'pause':
    case 'resume': {
      const agent = action === 'pause' ? 'paused' : 'live'
      fx.push({ kind: 'agent', state: agent })
      return { ...s, status: { ...s.status, agent } }
    }
    case 'clear':
      fx.push({ kind: 'clear_queue' })
      // Оптимистично убираем ожидающие; выполняющиеся не трогаем. Истину вернёт hello/refresh.
      return {
        ...s,
        queue: s.queue.filter((c) => c.status !== 'pending' && c.status !== 'thinking'),
      }
    case 'refresh':
      fx.push({ kind: 'fetch_queue' })
      return s
    case 'split': {
      const c = currentCard(s)
      if (!c || !canSplit(s)) return s
      fx.push({ kind: 'split', cardId: c.id, version: c.version })
      // Ждём card.update skipped этой карточки (→ IDLE, новые придут как card.new) или error.
      return { ...go(s, 'thinking'), steps: [], thinkingFor: c.id, thinkingEdit: true }
    }
    case 'look': {
      const c = currentCard(s)
      if (!c || !canLook(s)) return s
      fx.push({ kind: 'look', cardId: c.id, version: c.version })
      // Как после правки голосом: THINKING, уйти можно только по card.update этой карточки.
      return { ...go(s, 'thinking'), steps: [], thinkingFor: c.id, thinkingEdit: true }
    }
  }
}

const isWaiting = (s: AppState): boolean =>
  s.screen === 'thinking' ||
  ((s.screen === 'done' || s.screen === 'failed') && s.resume === 'thinking')

/**
 * Разбор ожидания после смены очереди. Из THINKING уходим к первой готовой карточке (ждали её
 * или новую). После голосовой правки — только по card.update правленой карточки (`updated`):
 * иначе показали бы старую версию. Ожидание, которое уже не имеет смысла (карточка пришла в
 * конечном статусе, её убрали, пользователь ушёл), сбрасываем, чтобы THINKING не повис.
 */
function resolveThinking(s: AppState, prev: CardT[], updated: string | null): AppState {
  const waiting = isWaiting(s)
  const c = s.queue.find((x) => x.id === s.thinkingFor)
  let hit: CardT | undefined
  let drop = false
  if (s.thinkingFor !== null) {
    if (s.thinkingEdit) {
      // 'thinking': сервер уже взял карточку в работу (card.update до готового результата)
      if (c?.status !== 'pending' && c?.status !== 'thinking') drop = true
      else if (c.status === 'pending' && c.id === updated) hit = c
    } else if (c?.status === 'pending') hit = c
    else if (c && c.status !== 'thinking') drop = true
  }
  if (!hit && !drop && !s.thinkingEdit && waiting) {
    const known = new Set(prev.map((x) => x.id))
    hit = s.queue.find((x) => x.status === 'pending' && !known.has(x.id))
  }
  const cleared: AppState =
    hit?.id === s.thinkingFor || drop ? { ...s, thinkingFor: null, thinkingEdit: false } : s
  if (drop) {
    if (s.screen === 'thinking') return go(cleared, 'idle')
    return cleared.resume === 'thinking' ? { ...cleared, resume: null } : cleared
  }
  if (!hit || !waiting) return cleared
  const shown = { ...cleared, thinkingFor: null, thinkingEdit: false, cardId: hit.id }
  return s.screen === 'thinking' ? go(shown, 'card') : { ...shown, resume: 'card' }
}

function withQueue(s: AppState, queue: CardT[], updated: string | null = null): AppState {
  return resolveThinking({ ...s, queue }, s.queue, updated)
}

const INTERRUPTIBLE: readonly Screen[] = ['idle', 'card', 'sending', 'thinking', 'done', 'failed']

/** Показывает DONE/FAILED поверх interruptible-экрана; возврат по `resume`. */
function interrupt(
  s: AppState,
  status: 'done' | 'failed',
  apply: (s: AppState) => AppState,
): AppState {
  if (!INTERRUPTIBLE.includes(s.screen)) return s
  const resume =
    s.screen === 'done' || s.screen === 'failed'
      ? s.resume
      : s.screen === 'sending'
        ? 'card'
        : s.screen
  return { ...go(apply(s), status), resume }
}

function transient(
  s: AppState,
  id: string,
  status: 'done' | 'failed',
  apply: (s: AppState) => AppState,
): AppState {
  // Неизвестный id тоже показываем: сервер сообщает о результате, даже если карточки нет в очереди.
  const mine = s.thinkingFor === id
  const cleared: AppState = {
    ...s,
    queue: setStatus(s.queue, id, status),
    thinkingFor: mine ? null : s.thinkingFor,
    thinkingEdit: mine ? false : s.thinkingEdit,
  }
  // Результат ожидаемой карточки закрывает ожидание: в THINKING не возвращаемся.
  const from = mine && s.screen === 'thinking' ? { ...cleared, screen: 'idle' as const } : cleared
  const out = interrupt(from, status, apply)
  return mine && out.resume === 'idle' ? { ...out, resume: null } : out
}

function errorText(e: { code: string; message: string }): string {
  if (e.message === PHOTO_UNAVAILABLE) return copy.failed.photoUnavailable
  if (e.message === SPLIT_UNAVAILABLE) return copy.failed.splitUnavailable
  return e.code === 'stale_card' ? copy.failed.stale : copy.failed.unknown
}

/** THINKING → FAILED: ожидание сброшено, после FAILED — IDLE. */
function failWait(s: AppState, text: string): AppState {
  return {
    ...go(s, 'failed'),
    thinkingFor: null,
    thinkingEdit: false,
    failureText: text,
    resume: null,
  }
}

/** SENDING берёт остаток окна у карточки: undo_ms пришёл с approved; executing = окно кончилось. */
/** undo отправлен, но сервер уже исполняет: сообщение уйдёт. */
function undoTooLate(s: AppState): AppState {
  return interrupt(s, 'failed', (x) => ({ ...x, failureText: copy.failed.undoFailed }))
}

function syncUndo(s: AppState): AppState {
  if (s.screen !== 'sending') return s
  const c = s.queue.find((x) => x.id === s.cardId)
  if (c?.status === 'executing') return s.undoing ? undoTooLate(s) : { ...s, undoLeftMs: 0 }
  return c?.status === 'approved' && c.undo_ms !== undefined ? { ...s, undoLeftMs: c.undo_ms } : s
}

function server(s: AppState, ev: Extract<AppEvent, { kind: 'server' }>['event']): AppState {
  switch (ev.type) {
    case 'hello': {
      // Итоги из recent показываем только для карточек, которые клиент уже отправил на выполнение.
      const sent = new Set(
        s.queue.filter((c) => c.status === 'approved' || c.status === 'executing').map((c) => c.id),
      )
      let next = withQueue(
        { ...s, status: ev.payload.status, unsynced: [] },
        normalize(ev.payload.queue),
      )
      for (const r of ev.payload.recent) {
        if (!sent.has(r.card_id)) continue
        next = r.ok
          ? transient(next, r.card_id, 'done', (x) => ({ ...x, doneSummary: r.summary }))
          : transient(next, r.card_id, 'failed', (x) => ({ ...x, failureText: r.error }))
      }
      return syncUndo(next.screen === 'pairing' ? go(next, 'idle') : next)
    }
    case 'status':
      return { ...s, status: ev.payload }
    case 'card.new':
      return withQueue(s, normalize([...s.queue, ev.payload]))
    case 'card.update': {
      const p = ev.payload
      if (!s.queue.some((c) => c.id === p.id)) return s
      return syncUndo(withQueue(s, normalize(s.queue.map((c) => (c.id === p.id ? p : c))), p.id))
    }
    case 'card.done':
      if (s.screen === 'sending' && s.undoing && s.cardId === ev.payload.card_id)
        return undoTooLate({ ...s, queue: setStatus(s.queue, ev.payload.card_id, 'done') })
      return transient(s, ev.payload.card_id, 'done', (x) => ({
        ...x,
        doneSummary: ev.payload.summary,
      }))
    case 'card.failed':
      return transient(s, ev.payload.card_id, 'failed', (x) => ({
        ...x,
        failureText: ev.payload.error,
      }))
    case 'card.thinking': {
      const next = { ...s, thinkingFor: ev.payload.card_id, steps: [] }
      return s.screen === 'idle' ? go(next, 'thinking') : next
    }
    case 'agent.step':
      return { ...s, steps: [...s.steps, ev.payload.text].slice(-STEPS_SHOWN) }
    case 'error': // вне THINKING UI для ошибок сервера нет; видимая ошибка — card.failed
      return s.screen === 'thinking' ? failWait(s, errorText(ev.payload)) : s
    case 'pong':
      return s
  }
}

function tick(s: AppState, dt: number, fx: Effect[]): AppState {
  const ms = s.screenMs + Math.max(0, dt)
  const t: AppState = {
    ...s,
    screenMs: ms,
    guardMs: Math.min(APPROVE_GUARD_MS, s.guardMs + Math.max(0, dt)),
    exitGuardMs: Math.min(EXIT_GUARD_MS, s.exitGuardMs + Math.max(0, dt)),
    menuMs: Math.min(MENU_BACKGROUND_GRACE_MS, s.menuMs + Math.max(0, dt)),
    peekMs: Math.min(TIMERS.idlePeekMs, s.peekMs + Math.max(0, dt)),
  }
  switch (s.screen) {
    case 'listening':
      return ms >= TIMERS.recordMs ? stopListening(t, fx) : t
    case 'thinking':
      if (ms >= TIMERS.thinkingTimeoutMs) return failWait(t, copy.failed.timeout)
      return ms >= TIMERS.thinkingSlowMs && !s.slow ? { ...t, slow: true } : t
    case 'sending':
      return s.undoLeftMs === null
        ? t
        : { ...t, undoLeftMs: Math.max(0, s.undoLeftMs - Math.max(0, dt)) }
    case 'done':
      return ms >= TIMERS.doneMs ? leaveTransient(t) : t
    case 'failed':
      return ms >= TIMERS.failedMs ? leaveTransient(t) : t
    default:
      return t
  }
}

function step(s: AppState, e: AppEvent, fx: Effect[]): AppState {
  switch (e.kind) {
    case 'gesture':
      return gesture(s, e.gesture, fx)
    case 'menu':
      return menu({ ...s, menuMs: 0 }, e.action, fx)
    case 'server':
      return server(s, e.event)
    case 'queue':
      return syncUndo(withQueue({ ...s, unsynced: [] }, normalize(e.queue)))
    case 'items':
      return {
        ...s,
        items: e.items,
        itemIndex: Math.min(
          s.itemIndex,
          Math.max(0, e.items.filter((i) => i.agent_id === s.agentId).length - 1),
        ),
      }
    case 'open_agent':
      // Вход на S6: с S1 (в CP2 — плитка агента); пока из `?preview=` и тестов.
      return s.screen === 'idle' ? { ...go(s, 'agent'), agentId: e.agentId, itemIndex: 0 } : s
    case 'pairing': {
      if (s.screen === 'listening') fx.push({ kind: 'mic_cancel' })
      const base = s.screen === 'pairing' ? s : go(s, 'pairing')
      return { ...base, token: null, pairing: { code: e.code, url: e.url } }
    }
    case 'connection': {
      if (s.screen === 'pairing') return s
      if (!e.up) {
        if (s.screen === 'offline') return s
        if (s.screen === 'listening') {
          fx.push({ kind: 'mic_cancel' })
          return { ...go(s, 'offline'), offlinePrev: s.listening?.returnTo ?? 'idle' }
        }
        return { ...go(s, 'offline'), offlinePrev: s.screen }
      }
      return s.screen === 'offline' ? { ...go(s, s.offlinePrev ?? 'idle'), offlinePrev: null } : s
    }
    case 'background': {
      // Приватность: фоновый плагин не пишет микрофон.
      if (s.screen !== 'listening' || s.menuMs < MENU_BACKGROUND_GRACE_MS) return s
      fx.push({ kind: 'mic_cancel' })
      return go(s, s.listening?.returnTo ?? 'idle')
    }
    case 'decide_failed': {
      const c = s.queue.find((x) => x.id === e.cardId)
      if (e.decision === 'undo') {
        // Отмена не дошла: сообщение уйдёт. Возвращаем approved и говорим об этом.
        const kept =
          c?.status === 'pending'
            ? s.queue.map((x) =>
                x.id === e.cardId
                  ? { ...x, status: 'approved' as const, version: x.version - 1 }
                  : x,
              )
            : s.queue
        return interrupt({ ...s, queue: kept }, 'failed', (x) => ({
          ...x,
          failureText: copy.failed.undoFailed,
        }))
      }
      const back =
        c?.status === 'approved' || c?.status === 'skipped'
          ? { ...s, queue: setStatus(s.queue, e.cardId, 'pending') }
          : s
      return interrupt(back, 'failed', (x) => ({ ...x, failureText: copy.failed.notSent }))
    }
    case 'mic_failed': {
      // Ответ мог прийти после отпускания/отмены: тогда показывать уже нечего.
      if (s.screen !== 'listening') return s
      const resume = s.listening?.returnTo === 'card' ? 'card' : null
      return { ...go(s, 'failed'), failureText: copy.failed.micUnavailable, resume }
    }
    case 'audio_level':
      return s.screen === 'listening' && Number.isFinite(e.level)
        ? { ...s, level: Math.min(1, Math.max(0, e.level)) }
        : s
    case 'tick':
      return tick(s, e.elapsedMs, fx)
    case 'restored': {
      const p = Snapshot.safeParse(e.snapshot)
      if (!p.success) return s
      const kept = p.data.queue.filter(isKept)
      const have = new Set(s.queue.map((c) => c.id))
      const next: AppState = {
        ...s,
        queue: normalize([...kept, ...s.queue]),
        unsynced: [...s.unsynced, ...kept.filter((c) => !have.has(c.id)).map((c) => c.id)],
        status: p.data.status ?? s.status,
        token: p.data.token ?? s.token,
      }
      return next.token !== null && next.screen === 'pairing' ? go(next, 'idle') : next
    }
  }
}

/** Что пользователь видит как «эту карточку»: смена любой части = другая карточка для тапа. */
function shown(s: AppState): string | null {
  const c = s.screen === 'card' ? currentCard(s) : undefined
  return c ? JSON.stringify([c.id, c.preview, c.actions]) : null
}

export function reduce(state: AppState, event: AppEvent): { state: AppState; effects: Effect[] } {
  const effects: Effect[] = []
  let next = settle(step(state, event, effects))
  // Карточка сменилась сама (THINKING, очередь, update) — тап ждёт защитный интервал.
  // Свайп и открытие по тапу — действие пользователя, он видел, что нажимает; skip (2×)
  // показывает следующую карточку сразу под пальцем, поэтому защита включается и там.
  // Из SENDING (отмена) защита нужна: человек не видел карточку, на которую вернулся.
  const byUser =
    event.kind === 'gesture' && event.gesture !== 'double_tap' && state.screen !== 'sending'
  if (shown(next) !== null && shown(next) !== shown(state))
    next = { ...next, guardMs: byUser ? APPROVE_GUARD_MS : 0 }
  // restored сам читает снимок: писать его обратно незачем.
  if (event.kind !== 'restored' && (next.queue !== state.queue || next.token !== state.token)) {
    effects.push({ kind: 'persist' })
  }
  return { state: next, effects }
}
