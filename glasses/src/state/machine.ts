import { z } from 'zod'
import { Card, PHOTO_UNAVAILABLE, SPLIT_UNAVAILABLE, Status } from '../api/types'
import type {
  AgentDraft,
  AgentTile,
  Card as CardT,
  DraftAnswer,
  DisplayMode,
  Item as ItemT,
  Receipt,
  Status as StatusT,
} from '../api/types'
import {
  APPROVE_GUARD_MS,
  EXIT_GUARD_MS,
  MENU_BACKGROUND_GRACE_MS,
  TIMERS,
  UNDO_RESERVE_MS,
  config,
} from '../config'
import { copy, setLang } from '../copy'
import { chunkText } from '../lib/budget'
import { failReason } from '../lib/failReason'
import { SEND_LINES, cardView, paginate, readPages, replyPages } from '../ui/reply'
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

/** Шаг S11': `ask` — вопрос q из ≤ FACTORY_ASKED, `rest` — «остальное додумаю», `sum` — «Понял так» с меню найма. */
export interface Interview {
  step: 'ask' | 'rest' | 'sum'
  q: number
  /** Выбранная строка списка: варианты вопроса, «Пропустить», «Хватит, делай» / «Нанять», «Поправить», «Отмена». */
  cursor: number
  answers: DraftAnswer[]
}

/** Вопросов анкеты на очках: дальше — «Остальное додумаю. Хочешь — уточни на телефоне» (F30-3). */
export const FACTORY_ASKED = 3
/** Строк меню найма на «Понял так»: нанять / поправить / отмена, без пробного прогона — без «Нанять» (F30-4). */
export const hireRows = (d: AgentDraft): number => (d.trial_error ? 2 : 3)

/** Сколько вопросов покажем на очках. */
export const askedOf = (d: AgentDraft): number => Math.min(d.questions.length, FACTORY_ASKED)

/** Строк в списке вопроса: варианты + «Пропустить» + «Хватит, делай». */
export const askRows = (d: AgentDraft, q: number): number =>
  (d.questions[q]?.options.length ?? 0) + 2

/** Ключ героя из `persona.avatar` (сборные аватары очкам не нужны). */
const heroOf = (p: AgentDraft['persona']): string | null =>
  p?.avatar.kind === 'hero' ? (p.avatar.key ?? null) : null

const interviewOf = (d: AgentDraft): Interview => ({
  step: askedOf(d) > 0 ? 'ask' : 'sum',
  q: 0,
  cursor: 0,
  answers: [],
})

/** Экраны, на которых импортированный черновик открывается сразу (спокойные: главный и списки). */
const IMPORT_SCREENS: Screen[] = ['idle', 'agent', 'item', 'more', 'people']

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
  | 'more' // S1 → «Ещё N»: остальные агенты списком
  | 'receipt' // S8: чек «что ушло»
  | 'undone' // тост «Отменил, ничего не ушло» после отмены в окне
  | 'newagent' // S11: «Понял так» — черновик нового агента
  | 'created' // тост «Агент создан» после тапа на S11
  | 'people' // S4: Входящие по людям
  | 'stopped' // тост «Больше не читаю этот чат» после пункта меню карточки
  | 'remembered' // S12: тост ««Агент» запомнил» после правки агента голосом

export interface Listening {
  via: 'hold' | 'menu'
  purpose: 'command' | 'edit' | 'agent'
  returnTo: 'idle' | 'card' | 'agent' | 'item' | 'newagent'
  /** purpose 'agent': дело, которому «сказать иначе». */
  itemId?: string
  /** purpose 'command': 'home' — создать агента, id агента — править его (api-contract «Голос: контекст экрана»). */
  context?: string
}

export interface AppState {
  screen: Screen
  /** Мс на текущем экране (копится из tick, сбрасывается при смене экрана). */
  screenMs: number
  /** Часы плагина (lib/clock) на момент последнего события; ставит app.dispatch, редьюсер сам времени не читает. */
  nowMs: number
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
  /** S2': выбранный пункт меню действий (actsOf); как `replyPage`, живёт, пока совпадает `replyKey`. */
  actIndex: number
  /** S2': меню действий открыто (двойной тап); свайп тогда двигает выбор, а не листает карточки. Живёт, пока совпадает `replyKey`. */
  actMenu: boolean
  /** S2': «Показать целиком» — полный текст по страницам (replyPage), тап на последней отправляет. Живёт, пока совпадает `replyKey`. */
  full: boolean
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
  /** Карточка, чей итог в doneSummary: строки DONE строятся из её действий. */
  doneCardId: string | null
  failureText: string
  /** Куда вернуться после DONE/FAILED: 'card' = к карточкам. */
  resume: Screen | null
  offlinePrev: Screen | null
  /** `offline`: бэкенд недоступен (pair/start не отвечает) — S20 показывает «Нет связи» вместо «введи код». */
  pairing: { code: string | null; url: string | null; offline?: true }
  /** Дела агентов (S6/S7). Пока только из моков (событие `items`), на проводе с CP2. */
  items: ItemT[]
  /** Агент, чей список открыт на S6/S7. */
  agentId: string | null
  /** Курсор в agentItems(state): S6 — выбранное дело, S7 — открытое. */
  itemIndex: number
  /** S7: выбранный пункт меню дела (itemActsOf) и дело, для которого он выбран; у другого дела — 0. */
  itemAt: { id: string; at: number } | null
  /** S7: тап по действию был, но сделать нечего (нет карточки или действия на сервере) — экран говорит об этом. */
  acted: boolean
  /** Плитки главного S1 (hello.agents, `agents`). Пусто — одна плитка Входящих из очереди. */
  agents: AgentTile[]
  /** S4: отправитель, чьи карточки открыты подряд (фильтр Входящих); null — все по важности. */
  person: string | null
  /** Курсор S4 по peopleOf(state). */
  personIndex: number
  /** Курсор S1 по строкам tileRows(state). */
  tileIndex: number
  /** Мс бегущей строки статуса выбранной колонки S1' (tick на idle); свайп и уход с экрана сбрасывают в 0. */
  marqueeMs: number
  /** Курсор списка «Ещё N» среди agents.slice(MAX_TILES - 1). */
  moreIndex: number
  /** Открытое на S7 дело (по id: upsert не должен подменить дело под тапом). */
  itemId: string | null
  /** Откуда пришли на SENDING: 'item' = с S7, возврат на S6/S7, а не к карточкам. */
  origin: 'card' | 'item'
  /** Дело, чья карточка открыта на экране карточки (тап по S7): полный текст до отправки. */
  errandItem: string | null
  /** Карточки, которые сервер пометил повторяемыми (`retry: true`): только им S7 шлёт decision 'retry'. */
  retryIds: string[]
  /** FAILED: карточка, которую можно повторить (`card.failed.retry`); тап шлёт decision 'retry'. */
  retryId: string | null
  /** S8: чек и его состояние; страница длинного текста. */
  receipt: { id: string; status: 'loading' | 'ready' | 'missing'; data: Receipt | null } | null
  receiptPage: number
  /** S14: номер куска суфлёра у открытого дела. */
  chunk: number
  /** THINKING после item.act: ждём item.upsert этого дела (с карточкой). */
  actingItem: string | null
  /** S11: черновик нового агента (`agent.draft`), живёт до создания или выхода. */
  draft: ({ id: string } & AgentDraft) | null
  /** S11': шаг анкеты (вопрос → «остальное додумаю» → «Понял так») и выбор в списке; null без черновика. */
  interview: Interview | null
  /** Импортированный по ссылке черновик (`origin: 'import'`), пока очки заняты: откроется, когда вернёмся на главный. */
  pendingDraft: ({ id: string } & AgentDraft) | null
  /** Черновик, пока ждём `agent.created`: на `trial_required` возвращаем S11' с причиной (F30-4). */
  hiring: ({ id: string } & AgentDraft) | null
  /** Кого наняли (тап на S11): имя и ключ героя-аватара (`persona.avatar.key`) для тоста, пока `draft` уже обнулён. */
  hired: { name: string; hero: string | null; built?: Record<string, string | number> } | null
  /** THINKING после голоса с контекстом: ждём `agent.draft` ('home') или `agent.edited` (id агента); куда вернуться потом. */
  ctx: { context: string; returnTo: Listening['returnTo'] } | null
  /** S12: что запомнил агент (имя и фраза бэкенда). */
  remembered: { name: string; text: string; handoff?: { from: string; to: string } } | null
}

export function initialState(screen: 'idle' | 'pairing' = 'idle'): AppState {
  return {
    screen,
    screenMs: 0,
    nowMs: config.demoNow.getTime(),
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
    actIndex: 0,
    actMenu: false,
    full: false,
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
    doneCardId: null,
    failureText: '',
    resume: null,
    offlinePrev: null,
    pairing: { code: null, url: null },
    items: [],
    agentId: null,
    itemIndex: 0,
    acted: false,
    agents: [],
    tileIndex: 0,
    marqueeMs: 0,
    person: null,
    personIndex: 0,
    moreIndex: 0,
    itemId: null,
    itemAt: null,
    origin: 'card',
    errandItem: null,
    retryIds: [],
    retryId: null,
    receipt: null,
    receiptPage: 0,
    chunk: 0,
    actingItem: null,
    draft: null,
    interview: null,
    pendingDraft: null,
    hiring: null,
    hired: null,
    ctx: null,
    remembered: null,
  }
}

// --- плитки главного (S1) ---

/** Колонок-агентов на S1' максимум (4-я — всегда «+ Новый агент»): больше агентов → MAX_TILES - 1 плитка и «Ещё N» (F5-3). */
export const MAX_TILES = 3

export type TileRow =
  { kind: 'agent'; tile: AgentTile } | { kind: 'more'; n: number } | { kind: 'new' }

const isInbox = (c: CardT): boolean => (c.agent_id ?? 'inbox') === 'inbox'

/** Ожидающие карточки агента, которых нет в делах (карточки дел и Поручений открывает S7, не список). */
const agentCardsOf = (s: AppState, agentId: string): CardT[] =>
  agentId === 'errands'
    ? []
    : s.queue.filter(
        (c) =>
          c.status === 'pending' &&
          (c.agent_id ?? 'inbox') === agentId &&
          !s.items.some((i) => i.card_id === c.id),
      )

/** Плитки: с сервера; пока их нет (старый бэкенд, до hello) — одна плитка Входящих из очереди. */
export function tilesOf(s: AppState): AgentTile[] {
  if (s.agents.length > 0) return s.agents
  const n = waitingCount(s)
  return [
    {
      id: 'inbox',
      name: copy.agent.names.inbox,
      icon_key: 'inbox',
      line: copy.idle.waiting(n),
      needs_you: n,
    },
  ]
}

/** Колонки S1': до MAX_TILES плиток (больше — две и «Ещё N»), последняя всегда «+ Новый агент». */
export function tileRows(s: AppState): TileRow[] {
  const all = tilesOf(s)
  const head: TileRow[] =
    all.length <= MAX_TILES
      ? all.map((tile) => ({ kind: 'agent', tile }))
      : [
          ...all.slice(0, MAX_TILES - 1).map((tile): TileRow => ({ kind: 'agent', tile })),
          { kind: 'more', n: all.length - (MAX_TILES - 1) },
        ]
  return [...head, { kind: 'new' }]
}

/** Агенты за строкой «Ещё N». */
export const moreTiles = (s: AppState): AgentTile[] => tilesOf(s).slice(MAX_TILES - 1)

/** S4: отправители ожидающих карточек Входящих (порядок очереди) и фраза сути первой карточки. */
export function peopleOf(s: AppState): { from: string; gist: string }[] {
  const out: { from: string; gist: string }[] = []
  for (const c of agentCardsOf(s, 'inbox'))
    if (!out.some((p) => p.from === c.from)) out.push({ from: c.from, gist: c.gist })
  return out
}

/** Сколько всего ждут тебя: шапка S1. */
export const needYouTotal = (s: AppState): number => tilesOf(s).reduce((n, t) => n + t.needs_you, 0)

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

/** S7 держит дело по id (upsert не подменяет его под тапом); S6 и без id — позиция курсора. */
export const currentItem = (s: AppState): ItemT | undefined =>
  s.screen !== 'agent' && s.itemId !== null
    ? s.items.find((i) => i.id === s.itemId)
    : agentItems(s)[s.itemIndex]

/** Пункты меню дела S7 (glasses-ux-v3): действие (вопрос агента, «Понял», чек), «сказать иначе», «назад». */
export type ItemAct = 'act' | 'say' | 'back'

export function itemActsOf(s: AppState): ItemAct[] {
  const it = currentItem(s)
  if (!it) return ['back']
  const hasAct =
    it.state === 'done' ? it.receipt_id !== undefined : it.ask !== undefined || isNote(it)
  return [
    ...(hasAct ? (['act'] as const) : []),
    ...(it.state === 'done' ? [] : (['say'] as const)),
    'back',
  ]
}

/** Выбранный пункт меню открытого дела (0 у другого дела). */
export function itemAtOf(s: AppState): number {
  return s.itemAt !== null && s.itemAt.id === s.itemId ? s.itemAt.at : 0
}

/** Новый список дел: курсор не выходит за список открытого агента. */
const withItems = (s: AppState, items: ItemT[]): AppState => ({
  ...s,
  items,
  itemIndex: Math.min(
    s.itemIndex,
    Math.max(0, items.filter((i) => i.agent_id === s.agentId).length - 1),
  ),
})

/** Страницы чека на S8 и строк на странице (контейнер `text` 180 px ≈ 27 px на строку). */
export const RECEIPT_LINES = 6
export const receiptPages = (s: AppState): string[] =>
  paginate(s.receipt?.data?.text ?? '', RECEIPT_LINES)

/** Вид дел открытого агента (F14): с плитки, по умолчанию карточки. */
export const displayModeOf = (s: AppState): DisplayMode =>
  s.agents.find((a) => a.id === s.agentId)?.display_mode ?? 'cards'

/** S14: куски длинного текста дела («сейчас»), которые листает свайп. */
export const promptChunks = (s: AppState): string[] => chunkText(currentItem(s)?.now ?? '')

// --- производные данные для экранов ---

const isHeld = (c: CardT): boolean =>
  c.status === 'approved' || c.status === 'executing' || c.status === 'expired'

/** Карточки для просмотра: pending + текущая, если она в approved/executing/expired. */
export function visibleCards(s: AppState): CardT[] {
  // Карточка дела открыта с S7: показываем только её (настройка cardId делает settle по делу).
  if (s.screen === 'card' && s.errandItem !== null)
    return s.queue.filter((c) => c.id === s.cardId && c.status === 'pending')
  return s.queue.filter(
    (c) =>
      (c.id === s.cardId && isHeld(c)) ||
      (agentCardsOf(s, s.agentId ?? 'inbox').includes(c) &&
        (s.person === null || c.from === s.person)),
  )
}

export const replyKeyOf = (c: CardT): string =>
  JSON.stringify([
    c.id,
    c.version,
    c.preview,
    c.incoming ?? null,
    c.actions,
    c.translation ?? null,
    c.reply_translation ?? null,
  ])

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

/** Пункты меню действий S2' (двойной тап): отправить, сказать иначе, позже; «показать целиком» — у длинного; «назад» — у карточки из списка людей. */
export type Act = 'send' | 'edit' | 'later' | 'whole' | 'back'

export function actsOf(s: AppState, c: CardT): Act[] {
  const v = cardView(c)
  return [
    'send',
    'edit',
    'later',
    ...(v.long || v.cut ? (['whole'] as const) : []),
    ...(s.person !== null ? (['back'] as const) : []),
  ]
}

/** Выбранный пункт меню действий текущей карточки (0 у новой версии/текста). */
export function actOf(s: AppState): number {
  const c = currentCard(s)
  return c && s.replyKey === replyKeyOf(c) ? s.actIndex : 0
}

/** Меню действий открыто на текущей карточке (двойной тап). */
export function menuOpen(s: AppState): boolean {
  const c = currentCard(s)
  return c !== undefined && s.replyKey === replyKeyOf(c) && s.actMenu
}

/** «Показать целиком» открыт на текущей карточке. */
export function fullOpen(s: AppState): boolean {
  const c = currentCard(s)
  return c !== undefined && s.replyKey === replyKeyOf(c) && s.full
}

/** Меню действий S2' есть у ждущей решения обычной карточки; у дела, «пока был на паузе» и несинхронной — прежние жесты. */
export function hasActs(s: AppState): boolean {
  const c = currentCard(s)
  return (
    c?.status === 'pending' &&
    s.errandItem === null &&
    c.source !== 'catch_up' &&
    !s.unsynced.includes(c.id)
  )
}

const turn = (s: AppState, card: CardT, page: number): AppState => {
  const same = s.replyKey === replyKeyOf(card)
  return {
    ...s,
    replyKey: replyKeyOf(card),
    replyPage: page,
    actIndex: same ? s.actIndex : 0,
    actMenu: same ? s.actMenu : false,
    full: same ? s.full : false,
  }
}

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
  return s.queue.filter((c) => c.status === 'pending' && isInbox(c)).length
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

/** S11' с черновиком: общий вход и для ответа на диктовку, и для импорта. */
const openDraft = (s: AppState, draft: { id: string } & AgentDraft): AppState => ({
  ...go(s, 'newagent'),
  draft,
  interview: interviewOf(draft),
  ctx: null,
})

function go(s: AppState, screen: Screen): AppState {
  const fromWork =
    s.screen === 'card' ||
    s.screen === 'sending' ||
    s.screen === 'done' ||
    s.screen === 'failed' ||
    s.screen === 'agent' ||
    s.screen === 'item' ||
    s.screen === 'more' ||
    s.screen === 'receipt' ||
    s.screen === 'undone' ||
    s.screen === 'stopped' ||
    s.screen === 'newagent' ||
    s.screen === 'created' ||
    s.screen === 'remembered' ||
    s.screen === 'people'
  return {
    ...s,
    retryId: null,
    errandItem: screen === 'card' ? s.errandItem : null,
    person: screen === 'idle' || screen === 'people' ? null : s.person,
    screen,
    agentId: screen === 'idle' ? null : s.agentId,
    exitGuardMs: screen === 'idle' && fromWork ? 0 : s.exitGuardMs,
    screenMs: 0,
    slow: false,
    undoing: false,
    level: 0,
    listening: screen === 'listening' ? s.listening : null,
  }
}

/** Убирает текущую карточку из показа: следующая на её месте, иначе IDLE. */
/** «Позже»: карточка уходит с решением skip. */
function skipCurrent(s: AppState, card: CardT, fx: Effect[]): AppState {
  fx.push({ kind: 'decide', cardId: card.id, decision: 'skip', version: card.version })
  return dropCurrent({ ...s, queue: setStatus(s.queue, card.id, 'skipped') })
}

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
    if (c?.status === 'pending')
      // Отмена прошла (или рестарт сервера вернул в pending): тост «Отменил, ничего не ушло», дальше к делу/карточкам.
      return { ...go(s, 'undone'), resume: s.origin === 'item' ? 'item' : 'card' }
    if (c?.status !== 'approved' && c?.status !== 'executing')
      return settle(go(s, s.origin === 'item' ? 'agent' : 'card'))
  }
  // Карточка дела на экране карточки: следим за делом — карточка могла смениться или закрыться.
  if (s.screen === 'card' && s.errandItem !== null) {
    const it = s.items.find((i) => i.id === s.errandItem)
    if (!it) return go(s, 'agent')
    const c = s.queue.find((x) => x.id === it.card_id && x.status === 'pending')
    if (!c) return { ...go(s, 'item'), itemId: it.id }
    return s.cardId === c.id ? s : { ...s, cardId: c.id }
  }
  // S7 открыто на деле, которого уже нет (закрыто на сервере): назад к списку.
  if (s.screen === 'item' && s.itemId !== null && !s.items.some((i) => i.id === s.itemId))
    return go(s, 'agent')
  const v = visibleCards(s)
  const at = v.findIndex((c) => c.id === s.cardId)
  if (at >= 0) return s.index === at ? s : { ...s, index: at }
  const onCard = s.screen === 'card' || s.offlinePrev === 'card' || s.listening?.returnTo === 'card'
  if (!onCard) return s
  const next = v[Math.min(s.index, v.length - 1)]
  if (next) return { ...s, cardId: next.id, index: Math.min(s.index, v.length - 1) }
  if (s.screen === 'card' && s.person !== null && peopleOf(s).length > 0)
    return { ...go(s, 'people'), cardId: null, index: 0, personIndex: 0 }
  return {
    ...s,
    cardId: null,
    index: 0,
    agentId: s.screen === 'card' ? null : s.agentId,
    screen: s.screen === 'card' ? 'idle' : s.screen,
    offlinePrev: s.offlinePrev === 'card' ? 'idle' : s.offlinePrev,
    listening:
      s.listening?.returnTo === 'card' ? { ...s.listening, returnTo: 'idle' } : s.listening,
  }
}

/** Конец DONE/FAILED: к карточкам, если пришли оттуда; иначе THINKING (если ждём) или IDLE. */
function leaveTransient(s: AppState): AppState {
  // Дело из S7: после отправки к списку дел, после отмены к самому делу.
  if (s.resume === 'agent') return { ...go(s, 'agent'), resume: null }
  if (s.resume === 'item')
    return { ...go(s, currentItem({ ...s, screen: 'item' }) ? 'item' : 'agent'), resume: null }
  const v = visibleCards(s)
  if (s.resume === 'card' && v.length > 0) {
    const keep = v.find((c) => c.id === s.cardId)
    const next = keep ?? v[Math.min(s.index, v.length - 1)]
    if (next) return { ...go(s, 'card'), cardId: next.id, resume: null }
  }
  if (s.resume === 'card' && s.person !== null && peopleOf(s).length > 0)
    return { ...go(s, 'people'), cardId: null, index: 0, personIndex: 0, resume: null }
  // Таймер THINKING после возврата идёт заново; потолок обеспечивает thinkingTimeoutMs.
  if (s.resume === 'thinking' || s.thinkingFor !== null)
    return { ...go(s, 'thinking'), steps: [], resume: null }
  return { ...go(s, 'idle'), resume: null }
}

/** Тап по плитке: Входящие с ожидающей карточкой — карточки (S2), остальные — список дел агента (S6). */
function openAgent(s: AppState, agentId: string): AppState {
  const first = agentCardsOf(s, agentId)[0]
  return first
    ? { ...go(s, 'card'), agentId, cardId: first.id }
    : { ...go(s, 'agent'), agentId, itemIndex: 0 }
}

/** Тап «отправить»: решение уходит на сервер, экран S5 с окном отмены. `origin` — куда вернуться. */
function approve(s: AppState, card: CardT, fx: Effect[], origin: 'card' | 'item'): AppState {
  fx.push({ kind: 'decide', cardId: card.id, decision: 'approve', version: card.version })
  return {
    ...turn(go(s, 'sending'), card, 0),
    cardId: card.id,
    origin,
    queue: setStatus(s.queue, card.id, 'approved'),
    undoLeftMs: null,
  }
}

/** Повтор неудавшейся отправки: как approve, но решение 'retry'; в очереди карточка снова approved. */
function retry(s: AppState, card: CardT, fx: Effect[], origin: 'card' | 'item'): AppState {
  fx.push({ kind: 'decide', cardId: card.id, decision: 'retry', version: card.version })
  return {
    ...turn(go(s, 'sending'), card, 0),
    cardId: card.id,
    origin,
    resume: null,
    queue: setStatus(s.queue, card.id, 'approved'),
    undoLeftMs: null,
  }
}

/** Заметка: дело ждёт пользователя, но тапнуть нечего (ни карточки, ни вопроса агента). */
export const isNote = (it: ItemT): boolean =>
  it.state === 'needs_you' && it.card_id === undefined && it.ask === undefined

/** Тап по действию на S7: чек, подтверждение карточки дела или повтор; иначе делать нечего. */
function itemAct(s: AppState, fx: Effect[]): AppState {
  const it = currentItem(s)
  if (!it) return s
  if (it.state === 'done') {
    if (it.receipt_id === undefined) return s
    fx.push({ kind: 'fetch_receipt', id: it.receipt_id })
    return {
      ...go(s, 'receipt'),
      receipt: { id: it.receipt_id, status: 'loading', data: null },
      receiptPage: 0,
    }
  }
  const c = it.card_id === undefined ? undefined : s.queue.find((x) => x.id === it.card_id)
  // Защита от случайного тапа при входе на экран: отправка только после APPROVE_GUARD_MS.
  if (s.screenMs < APPROVE_GUARD_MS) return s
  // Тап не отправляет: сначала карточка целиком (что именно уйдёт), отправка — тапом после конца текста.
  if (c?.status === 'pending')
    return { ...turn(go(s, 'card'), c, 0), cardId: c.id, errandItem: it.id }
  if (c?.status === 'failed' && s.retryIds.includes(c.id)) return retry(s, c, fx, 'item')
  // Дела без карточки (или с неповторяемой ошибкой), но с вопросом агента («Напомнить им сейчас?»): бэкенд готовит карточку, ждём item.upsert.
  const remind = c?.status === 'failed' || (it.card_id === undefined && it.state !== 'failed')
  if (remind && it.ask !== undefined) {
    fx.push({ kind: 'item_act', itemId: it.id })
    return { ...go(s, 'thinking'), steps: [], actingItem: it.id }
  }
  // Заметка агента (позвал пользователя): ни карточки, ни вопроса — тап «Понял» закрывает дело, ничего не уходит.
  if (isNote(it)) {
    fx.push({ kind: 'item_dismiss', itemId: it.id })
    return { ...go(s, 'agent'), itemId: null }
  }
  return { ...s, acted: true }
}

function startListening(
  s: AppState,
  purpose: 'command' | 'edit' | 'agent',
  via: 'hold' | 'menu',
  fx: Effect[],
  context?: string,
): AppState {
  // Внутри агента (S6/S7) удержание — «сказать иначе» для дела; без дела сказать нечего (бэкенд ждёт item_id).
  const item = purpose === 'agent' ? currentItem(s) : undefined
  if (purpose === 'agent' && (!item || s.agentId === null)) return s
  const returnTo =
    s.screen === 'card' || s.screen === 'newagent' || s.screen === 'agent' || s.screen === 'item'
      ? s.screen
      : 'idle'
  fx.push(
    item && s.agentId !== null
      ? { kind: 'mic', on: true, purpose, agentId: s.agentId, itemId: item.id }
      : purpose === 'edit' && s.cardId !== null
        ? { kind: 'mic', on: true, purpose, cardId: s.cardId }
        : context !== undefined
          ? { kind: 'mic', on: true, purpose, context }
          : { kind: 'mic', on: true, purpose },
  )
  const listening: Listening = {
    via,
    purpose,
    returnTo,
    ...(item && { itemId: item.id }),
    ...(context !== undefined && { context }),
  }
  return { ...go({ ...s, listening }, 'listening'), listening }
}

function stopListening(s: AppState, fx: Effect[]): AppState {
  fx.push({ kind: 'mic', on: false })
  const edit = s.listening?.purpose === 'edit'
  // «Сказать иначе»: ждём item.upsert этого дела (S9 с шапкой агента), как после item.act.
  const acting = s.listening?.purpose === 'agent' ? (s.listening.itemId ?? null) : null
  return {
    ...go(s, 'thinking'),
    steps: [],
    thinkingFor: edit ? s.cardId : null,
    thinkingEdit: edit,
    actingItem: acting,
    ctx:
      s.listening?.context !== undefined
        ? { context: s.listening.context, returnTo: s.listening.returnTo }
        : null,
  }
}

/**
 * Удержание внутри агента (S6/S7/S14). Дело Поручений — «сказать иначе» (purpose 'agent', контракт не меняется);
 * остальные агенты и пустой список — править самого агента (context = его id, F12).
 */
function holdInAgent(s: AppState, fx: Effect[], via: Listening['via'] = 'hold'): AppState {
  if (s.agentId === 'errands') return currentItem(s) ? startListening(s, 'agent', via, fx) : s
  return s.agentId === null ? s : startListening(s, 'command', via, fx, s.agentId)
}

/** Соседняя карточка очереди (свайп); с краёв остаёмся на месте. */
function nextCard(s: AppState, step: -1 | 1): AppState {
  const v = visibleCards(s)
  const to = Math.max(0, Math.min(v.length - 1, s.index + step))
  const next = v[to]
  return next && to !== s.index ? { ...s, cardId: next.id, index: to } : s
}

/** Пункт меню действий S2' выполняется. «Отправить» длинного черновика сперва показывает его целиком (spec-v2 §0.3). */
function doAct(s: AppState, card: CardT, act: Act, fx: Effect[]): AppState {
  if (act === 'edit')
    return startListening({ ...turn(s, card, 0), actMenu: false }, 'edit', 'menu', fx)
  if (act === 'later') return skipCurrent(s, card, fx)
  if (act === 'back') return { ...go(s, 'people'), cardId: null, index: 0 }
  if (act === 'whole' || cardView(card).long)
    return { ...turn(s, card, 0), full: true, actMenu: false }
  return approve(s, card, fx, 'card')
}

/**
 * S2' (glasses-ux-v3 §0.3, решение 27.11): свайп — следующая карточка, тап — главное действие, двойной тап —
 * меню действий (свайп выбирает, тап выполняет, двойной тап закрывает). Длинный черновик: тап открывает его
 * целиком, листается свайпом, тап на последней странице отправляет, двойной тап — назад.
 * null — жест здесь не обрабатывается (удержание и прочее).
 */
function actCard(
  s: AppState,
  card: CardT,
  g: Extract<AppEvent, { kind: 'gesture' }>['gesture'],
  fx: Effect[],
): AppState | null {
  const swipe = g === 'swipe_up' || g === 'swipe_down'
  if (fullOpen(s)) {
    const at = replyPageOf(s)
    if (g === 'double_tap') return { ...turn(s, card, 0), full: false }
    if (swipe)
      return g === 'swipe_down' && !replyDone(s)
        ? turn(s, card, at + 1)
        : g === 'swipe_up' && at > 0
          ? turn(s, card, at - 1)
          : s
    if (g !== 'tap' || s.guardMs < APPROVE_GUARD_MS) return g === 'tap' ? s : null
    return replyDone(s) ? approve(s, card, fx, 'card') : turn(s, card, at + 1)
  }
  if (menuOpen(s)) {
    const acts = actsOf(s, card)
    const at = Math.min(actOf(s), acts.length - 1)
    if (g === 'double_tap') return { ...turn(s, card, 0), actMenu: false, actIndex: 0 }
    if (swipe) {
      const to = Math.max(0, Math.min(acts.length - 1, at + (g === 'swipe_up' ? -1 : 1)))
      return { ...turn(s, card, 0), actMenu: true, actIndex: to }
    }
    const act = acts[at] ?? 'send'
    if (g !== 'tap' || (act === 'send' && s.guardMs < APPROVE_GUARD_MS))
      return g === 'tap' ? s : null
    return doAct(s, card, act, fx)
  }
  if (g === 'double_tap') return { ...turn(s, card, 0), actMenu: true, actIndex: 0 }
  if (swipe) return nextCard(s, g === 'swipe_up' ? -1 : 1)
  if (g === 'tap') return s.guardMs < APPROVE_GUARD_MS ? s : doAct(s, card, 'send', fx)
  return null
}

function gesture(
  s: AppState,
  g: Extract<AppEvent, { kind: 'gesture' }>['gesture'],
  fx: Effect[],
): AppState {
  switch (s.screen) {
    case 'idle': {
      // S21: Helmi отдыхает — открывать нечего и говорить нечего, только выход.
      if (s.status.agent === 'resting') {
        if (g === 'double_tap' && s.exitGuardMs >= EXIT_GUARD_MS) fx.push({ kind: 'shutdown' })
        return s
      }
      const rows = tileRows(s)
      if (g === 'swipe_up' || g === 'swipe_down')
        return {
          ...s,
          marqueeMs: 0,
          tileIndex: Math.max(
            0,
            Math.min(rows.length - 1, s.tileIndex + (g === 'swipe_up' ? -1 : 1)),
          ),
        }
      if (g === 'tap') {
        const row = rows[Math.min(s.tileIndex, rows.length - 1)]
        if (!row) return s
        if (row.kind === 'new') return startListening(s, 'command', 'menu', fx, 'home')
        return row.kind === 'more' ? { ...go(s, 'more'), moreIndex: 0 } : openAgent(s, row.tile.id)
      }
      if (g === 'double_tap') {
        // Двойной тап «пропустить» только что привёл сюда: второй не должен закрыть плагин.
        if (s.exitGuardMs < EXIT_GUARD_MS) return s
        fx.push({ kind: 'shutdown' })
        return s
      }
      if (g === 'long_press') return startListening(s, 'command', 'hold', fx, 'home')
      return s
    }
    case 'card': {
      const card = currentCard(s)
      // Карточки одного человека (S4 → тап): двойной тап — назад к списку, не «пропустить».
      if (s.person !== null && g === 'double_tap' && !(card && hasActs(s)))
        return { ...go(s, 'people'), cardId: null, index: 0 }
      // Карточка дела: двойной тап — назад к делу (не «пропустить»), удержание не правит чужую карточку.
      if (s.errandItem !== null) {
        if (g === 'double_tap') return { ...go(s, 'item'), itemId: s.errandItem }
        if (g === 'long_press') return s
      }
      if (card && s.unsynced.includes(card.id)) {
        // Снимок не доказывает, что карточка ещё ждёт: решение — только после hello/queue.
        if (g === 'double_tap') return dropCurrent(s)
        if (g === 'tap' || g === 'long_press') return s
      }
      if (card && hasActs(s)) {
        const r = actCard(s, card, g, fx)
        if (r) return r
      } else if (g === 'tap') {
        if (card?.status !== 'pending' || s.guardMs < APPROVE_GUARD_MS) return s
        // Ответ не показан до конца: тап листает, а не отправляет (spec-v2 §0.3).
        if (!replyDone(s)) return turn(s, card, replyPageOf(s) + 1)
        // «Пока был на паузе»: ничего не отправляется, окна отмены нет — карточка просто уходит.
        if (card.source === 'catch_up') {
          fx.push({ kind: 'decide', cardId: card.id, decision: 'approve', version: card.version })
          return dropCurrent({ ...s, queue: setStatus(s.queue, card.id, 'skipped') })
        }
        return approve(s, card, fx, s.errandItem !== null ? 'item' : 'card')
      }
      if (g === 'double_tap') {
        if (card?.status === 'pending') return skipCurrent(s, card, fx)
        return dropCurrent(s)
      }
      if (g === 'swipe_up' || g === 'swipe_down') {
        // Сначала листаем ответ; на краю страниц свайп — к соседней карточке.
        const at = replyPageOf(s)
        if (card && g === 'swipe_down' && !replyDone(s)) return turn(s, card, at + 1)
        if (card && g === 'swipe_up' && at > 0) return turn(s, card, at - 1)
        return nextCard(s, g === 'swipe_up' ? -1 : 1)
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
      return g === 'double_tap'
        ? { ...go(s, 'idle'), thinkingFor: null, actingItem: null, ctx: null }
        : s
    case 'people': {
      const people = peopleOf(s)
      const at = Math.min(s.personIndex, Math.max(0, people.length - 1))
      if (g === 'double_tap') return { ...go(s, 'idle'), agentId: null, personIndex: 0 }
      if (g === 'swipe_up' || g === 'swipe_down')
        return {
          ...s,
          personIndex: Math.max(0, Math.min(people.length - 1, at + (g === 'swipe_up' ? -1 : 1))),
        }
      const who = people[at]
      const first = who && agentCardsOf(s, 'inbox').find((c) => c.from === who.from)
      if (g === 'tap' && who && first)
        return { ...go(s, 'card'), agentId: 'inbox', person: who.from, cardId: first.id, index: 0 }
      return s
    }
    case 'agent': {
      if (g === 'double_tap') return { ...go(s, 'idle'), agentId: null, itemIndex: 0 }
      if (g === 'long_press') return holdInAgent(s, fx)
      if (g === 'tap') {
        const it = agentItems(s)[s.itemIndex]
        return it ? { ...go(s, 'item'), acted: false, itemId: it.id, itemAt: null, chunk: 0 } : s
      }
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
      if (g === 'double_tap') return { ...go(s, 'agent'), itemId: null }
      if (displayModeOf(s) === 'prompter' && (g === 'swipe_up' || g === 'swipe_down')) {
        const last = promptChunks(s).length - 1
        return { ...s, chunk: Math.max(0, Math.min(last, s.chunk + (g === 'swipe_up' ? -1 : 1))) }
      }
      const acts = itemActsOf(s)
      if (g === 'swipe_up' || g === 'swipe_down') {
        const at = Math.max(0, Math.min(acts.length - 1, itemAtOf(s) + (g === 'swipe_up' ? -1 : 1)))
        return s.itemId === null ? s : { ...s, itemAt: { id: s.itemId, at } }
      }
      if (g === 'tap') {
        const act = acts[itemAtOf(s)] ?? 'back'
        // Защита от случайного тапа при входе на экран, как у действия дела (itemAct).
        if (act === 'say') return s.screenMs < APPROVE_GUARD_MS ? s : holdInAgent(s, fx, 'menu')
        return act === 'back' ? { ...go(s, 'agent'), itemId: null } : itemAct(s, fx)
      }
      if (g === 'long_press') return holdInAgent(s, fx)
      return s
    }
    case 'newagent': {
      const d = s.draft
      const iv = s.interview
      if (d === null || iv === null) return go(s, 'idle')
      // Двойной тап — назад, ничего не создано; удержание — новая диктовка на главном (новый черновик, контракт).
      if (g === 'double_tap') return { ...go(s, 'idle'), draft: null, interview: null }
      if (g === 'long_press') return startListening(s, 'command', 'hold', fx, 'home')
      const rows = iv.step === 'ask' ? askRows(d, iv.q) : iv.step === 'sum' ? hireRows(d) : 1
      if (g === 'swipe_up' || g === 'swipe_down') {
        const cursor = Math.max(0, Math.min(rows - 1, iv.cursor + (g === 'swipe_up' ? -1 : 1)))
        return { ...s, interview: { ...iv, cursor } }
      }
      if (g !== 'tap') return s
      if (iv.step === 'rest') return { ...s, interview: { ...iv, step: 'sum', cursor: 0 } }
      if (iv.step === 'ask') {
        const options = d.questions[iv.q]?.options.length ?? 0
        // «Хватит, делай»: остальное додумывается, дальше — «Понял так».
        if (iv.cursor === options + 1) return { ...s, interview: { ...iv, step: 'sum', cursor: 0 } }
        const answers = [
          ...iv.answers,
          { question: iv.q, option: iv.cursor < options ? iv.cursor : null },
        ]
        const q = iv.q + 1
        const step = q < askedOf(d) ? 'ask' : d.questions.length > askedOf(d) ? 'rest' : 'sum'
        return { ...s, interview: { step, q, cursor: 0, answers } }
      }
      // «Понял так»: нанять / поправить (диктовка) / отмена. Без прогона «Нанять» нет: пункты сдвинуты на один.
      const at = iv.cursor + (d.trial_error ? 1 : 0)
      if (at === 1) return startListening(s, 'command', 'menu', fx, 'home')
      if (at === 2) return { ...go(s, 'idle'), draft: null, interview: null }
      fx.push(
        iv.answers.length > 0
          ? { kind: 'agent_create', draftId: d.id, answers: iv.answers }
          : { kind: 'agent_create', draftId: d.id },
      )
      // Тост «создан» — только по `agent.created`; до него ждём (THINKING), ошибка сервера → FAILED.
      return {
        ...go(s, 'thinking'),
        steps: [],
        draft: null,
        interview: null,
        hiring: d,
        hired: {
          name: d.spec.name,
          hero: heroOf(d.persona),
          ...(d.persona?.avatar.kind === 'built' && d.persona.avatar.parts
            ? { built: d.persona.avatar.parts }
            : {}),
        },
        ctx: { context: CREATE_CTX, returnTo: 'idle' },
      }
    }
    case 'created':
    case 'remembered':
      return g === 'double_tap' ? leaveTransient(s) : s
    case 'more': {
      const list = moreTiles(s)
      if (g === 'double_tap') return go(s, 'idle')
      if (g === 'swipe_up' || g === 'swipe_down')
        return {
          ...s,
          moreIndex: Math.max(
            0,
            Math.min(list.length - 1, s.moreIndex + (g === 'swipe_up' ? -1 : 1)),
          ),
        }
      const tile = list[s.moreIndex]
      return g === 'tap' && tile ? openAgent(s, tile.id) : s
    }
    case 'receipt': {
      if (g === 'double_tap') return { ...go(s, 'item'), receipt: null }
      if (g === 'swipe_up' || g === 'swipe_down') {
        const last = receiptPages(s).length - 1
        return {
          ...s,
          receiptPage: Math.max(0, Math.min(last, s.receiptPage + (g === 'swipe_up' ? -1 : 1))),
        }
      }
      return s
    }
    case 'failed': {
      // Ошибку можно повторить: тап шлёт decision 'retry' с версией карточки (сервер ведёт её через окно отмены).
      const c = s.retryId === null ? undefined : s.queue.find((x) => x.id === s.retryId)
      if (g === 'tap' && c?.status === 'failed')
        return retry(s, c, fx, s.resume === 'agent' ? 'item' : 'card')
      return g === 'double_tap' ? leaveTransient(s) : s
    }
    case 'done':
    case 'undone':
    case 'stopped':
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
    case 'people':
      if (s.screen !== 'card' || s.errandItem !== null) return s
      return { ...go(s, 'people'), agentId: 'inbox', cardId: null, index: 0, personIndex: 0 }
    case 'importance':
      return s.screen === 'people' ? openAgent(go(s, 'card'), 'inbox') : s
    case 'stop_reading': {
      // Только Входящие: карточка дела и чужие агенты чат не читают.
      const c = currentCard(s)
      if (s.screen !== 'card' || !c || s.errandItem !== null || (s.agentId ?? 'inbox') !== 'inbox')
        return s
      fx.push({ kind: 'stop_reading', cardId: c.id })
      // Остальные карточки чата закроет сервер (card.update skipped); эту уводим сразу.
      return {
        ...go({ ...s, queue: setStatus(s.queue, c.id, 'skipped') }, 'stopped'),
        resume: 'card',
      }
    }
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
  // Ждём дело агента (item.act, «сказать иначе»): конец — item.upsert, новая карточка не уводит на S2.
  if (!hit && !drop && !s.thinkingEdit && waiting && s.actingItem === null) {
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
  const shown = { ...cleared, thinkingFor: null, thinkingEdit: false, ctx: null, cardId: hit.id }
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
        ? s.origin === 'item'
          ? 'agent'
          : 'card'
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

/** Синтетическая причина от клиента: команда не ушла, сети нет (app.ts → `error`). */
export const OFFLINE = 'offline'

/** `ctx.context` ожидания создания агента после тапа на S11 (не id агента и не 'home'). */
const CREATE_CTX = 'create'
const NOT_EDIT_CTX: readonly string[] = ['home', CREATE_CTX]

function errorText(e: { code: string; message: string }): string {
  if (e.message === OFFLINE) return copy.failed.offline
  if (e.code === 'unknown_draft') return copy.failed.draftGone
  if (e.message === 'paused') return copy.failed.paused
  if (e.message === 'ai_off') return copy.failed.aiOff
  if (e.message === 'no_speech') return copy.failed.noSpeech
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
    actingItem: null,
    ctx: null,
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
  // F21-1: язык меняется до любого текста этого события; экран перерисует dispatch.
  const lang =
    ev.type === 'hello'
      ? ev.payload.status.lang
      : ev.type === 'status'
        ? ev.payload.lang
        : undefined
  if (lang) setLang(lang)
  switch (ev.type) {
    case 'hello': {
      // Итоги из recent показываем только для карточек, которые клиент уже отправил на выполнение.
      const sent = new Set(
        s.queue.filter((c) => c.status === 'approved' || c.status === 'executing').map((c) => c.id),
      )
      const { agents, items } = ev.payload
      const base = { ...s, status: ev.payload.status, unsynced: [], agents: agents ?? s.agents }
      let next = withQueue(items ? withItems(base, items) : base, normalize(ev.payload.queue))
      for (const r of ev.payload.recent) {
        if (!sent.has(r.card_id)) continue
        if (r.ok) {
          next = transient(next, r.card_id, 'done', (x) => ({
            ...x,
            doneSummary: r.summary,
            doneCardId: r.card_id,
          }))
          continue
        }
        // Повторяемая ошибка остаётся повторяемой: hello.queue неактивных карточек не несёт, берём свою
        // и ставим версию сервера (retry-решение сверяет её).
        const mine = s.queue.find((c) => c.id === r.card_id)
        const version = r.retry === true ? r.version : undefined
        if (mine && version !== undefined)
          next = {
            ...next,
            queue: [
              ...next.queue.filter((c) => c.id !== r.card_id),
              { ...mine, status: 'failed', version },
            ],
          }
        next = transient(next, r.card_id, 'failed', (x) => ({
          ...x,
          failureText: failReason(r.error),
        }))
        if (mine && version !== undefined)
          next = { ...next, retryIds: [...next.retryIds, r.card_id] }
        if (mine && version !== undefined && next.screen === 'failed')
          next = { ...next, retryId: r.card_id }
      }
      return syncUndo(next.screen === 'pairing' ? go(next, 'idle') : next)
    }
    case 'status':
      return { ...s, status: ev.payload }
    case 'agents': {
      const next = { ...s, agents: ev.payload.agents }
      // Агента удалили, пока очки внутри: назад на главный (S1).
      const gone =
        s.agentId !== null && s.agentId !== 'inbox' && !next.agents.some((a) => a.id === s.agentId)
      const inside =
        s.screen === 'agent' || s.screen === 'item' || s.screen === 'card' || s.screen === 'receipt'
      return gone && inside ? go(next, 'idle') : next
    }
    case 'agent.draft': {
      // Импорт по ссылке с телефона (диктовки нет): открывается из главного и списков; карточку, запись голоса и
      // всё прочее не перебивает — ждёт возврата на главный (reduce).
      if (ev.payload.origin === 'import') {
        const draft = { id: ev.payload.draft_id, ...ev.payload }
        return IMPORT_SCREENS.includes(s.screen)
          ? openDraft({ ...s, pendingDraft: null }, draft)
          : { ...s, pendingDraft: draft }
      }
      // Только как ответ на нашу диктовку на главном; опоздавший черновик (ушли двойным тапом) не оживляем.
      return s.screen === 'thinking' && s.ctx?.context === 'home'
        ? {
            ...go(s, 'newagent'),
            draft: { id: ev.payload.draft_id, ...ev.payload },
            interview: interviewOf(ev.payload),
            ctx: null,
          }
        : s
    }
    case 'agent.created':
      // Плитка приходит следом событием `agents`.
      return s.screen === 'thinking' && s.ctx?.context === CREATE_CTX
        ? { ...go(s, 'created'), ctx: null, hiring: null }
        : s
    case 'agent.edited': {
      const name = s.agents.find((a) => a.id === ev.payload.agent_id)?.name ?? ''
      const toast = { remembered: { name, text: ev.payload.toast } }
      if (s.screen === 'thinking' && s.ctx !== null && !NOT_EDIT_CTX.includes(s.ctx.context))
        return {
          ...go(s, 'remembered'),
          ...toast,
          resume: s.ctx.returnTo === 'agent' || s.ctx.returnTo === 'item' ? s.ctx.returnTo : null,
          ctx: null,
          thinkingFor: null,
        }
      // Опоздал (ждать перестали) или правка с другого устройства: идемпотентная информация, тост на S1/S6/S7.
      if (s.screen === 'idle' || s.screen === 'agent' || s.screen === 'item')
        return { ...go(s, 'remembered'), ...toast, resume: s.screen === 'idle' ? null : s.screen }
      return s
    }
    case 'agent.handoff':
      // F23: тост передачи — только на спокойных экранах, карточку и ввод он не перебивает.
      if (s.screen === 'idle' || s.screen === 'agent' || s.screen === 'item')
        return {
          ...go(s, 'remembered'),
          remembered: {
            name: '',
            text: ev.payload.line,
            handoff: { from: ev.payload.from, to: ev.payload.to },
          },
          resume: s.screen === 'idle' ? null : s.screen,
        }
      return s
    case 'item.upsert': {
      const it = ev.payload
      const next = withItems(
        s,
        s.items.some((i) => i.id === it.id)
          ? s.items.map((i) => (i.id === it.id ? it : i))
          : [...s.items, it],
      )
      // Ответ на item.act: дело готово (карточка есть) — обратно на S7, тап откроет её.
      return s.actingItem === it.id && s.screen === 'thinking' && it.state !== 'working'
        ? { ...go(next, 'item'), itemId: it.id, actingItem: null }
        : next
    }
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
        doneCardId: ev.payload.card_id,
      }))
    case 'card.failed': {
      const out = transient(s, ev.payload.card_id, 'failed', (x) => ({
        ...x,
        failureText: failReason(ev.payload.error),
      }))
      if (ev.payload.retry !== true) return out
      const known = { ...out, retryIds: [...out.retryIds, ev.payload.card_id] }
      return out.screen === 'failed' ? { ...known, retryId: ev.payload.card_id } : known
    }
    case 'card.thinking': {
      const next = { ...s, thinkingFor: ev.payload.card_id, steps: [] }
      return s.screen === 'idle' ? go(next, 'thinking') : next
    }
    case 'agent.step':
      return { ...s, steps: [...s.steps, ev.payload.text].slice(-STEPS_SHOWN) }
    case 'error': // вне THINKING UI для ошибок сервера нет; видимая ошибка — card.failed
      // item.act отклонён (пауза, у дела уже есть карточка, дело закрыто): назад на S7 с пометкой «недоступно».
      // Нанять без пробного прогона нельзя (F30-4): тот же S11' без «Нанять», с причиной; черновик на сервере остался.
      if (
        ev.payload.code === 'trial_required' &&
        s.screen === 'thinking' &&
        s.ctx?.context === CREATE_CTX &&
        s.hiring !== null
      ) {
        const draft = { ...s.hiring, trial_error: s.hiring.trial_error ?? ('model' as const) }
        delete draft.trial
        return {
          ...go(s, 'newagent'),
          draft,
          interview: { step: 'sum', q: 0, cursor: 0, answers: [] },
          hiring: null,
          hired: null,
          ctx: null,
        }
      }
      if (s.actingItem !== null && s.screen === 'thinking')
        return { ...go(s, 'item'), itemId: s.actingItem, actingItem: null, acted: true }
      return s.screen === 'thinking' ? failWait(s, errorText(ev.payload)) : s
    case 'pong':
    case 'privacy.changed': // режим приватности — настройка телефона, очкам нечего показывать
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
    marqueeMs: s.screen === 'idle' ? s.marqueeMs + Math.max(0, dt) : 0,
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
      // С «Повторить» экран ждёт тапа: за 2 с человек не успеет решить.
      return s.retryId === null && ms >= TIMERS.failedMs ? leaveTransient(t) : t
    case 'undone':
    case 'stopped':
      return ms >= TIMERS.toastMs ? leaveTransient(t) : t
    case 'remembered':
      return ms >= TIMERS.rememberedMs ? leaveTransient(t) : t
    case 'created':
      return ms >= TIMERS.createdMs ? { ...leaveTransient(t), tileIndex: 0 } : t // курсор S1 — на первую плитку (иначе сдвиг попадает на «+ Новый агент»)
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
      return withItems(s, e.items)
    case 'receipt':
      // Ответ мог прийти после ухода с S8 или относиться к другому чеку.
      return s.receipt?.id === e.receipt.id
        ? { ...s, receipt: { id: e.receipt.id, status: 'ready', data: e.receipt }, receiptPage: 0 }
        : s
    case 'receipt_failed':
      return s.receipt?.id === e.id && s.receipt.status === 'loading'
        ? { ...s, receipt: { ...s.receipt, status: 'missing' } }
        : s
    case 'open_agent':
      // Вход на S6: с S1 (в CP2 — плитка агента); пока из `?preview=` и тестов.
      return s.screen === 'idle' ? { ...go(s, 'agent'), agentId: e.agentId, itemIndex: 0 } : s
    case 'pairing': {
      if (s.screen === 'listening') fx.push({ kind: 'mic_cancel' })
      const base = s.screen === 'pairing' ? s : go(s, 'pairing')
      // Пустой код — очередная попытка: «Нет связи» снимает только настоящий код.
      const offline = e.code === null && s.pairing.offline === true
      return {
        ...base,
        token: null,
        pairing: { code: e.code, url: e.url, ...(offline ? { offline } : {}) },
      }
    }
    case 'connection': {
      if (s.screen === 'pairing')
        return e.up || s.pairing.offline ? s : { ...s, pairing: { ...s.pairing, offline: true } }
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
      if (e.decision === 'retry') {
        // Повтор не дошёл: ничего не ушло, карточка снова failed, экран говорит об этом.
        const back = c?.status === 'approved' ? setStatus(s.queue, e.cardId, 'failed') : s.queue
        return interrupt({ ...s, queue: back }, 'failed', (x) => ({
          ...x,
          failureText: copy.failed.notSent,
        }))
      }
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
    case 'item_act_failed':
      return s.actingItem === e.itemId && s.screen === 'thinking'
        ? { ...go(s, 'item'), actingItem: null, acted: true }
        : s
    case 'mic_failed': {
      // Ответ мог прийти после отпускания/отмены: тогда показывать уже нечего.
      if (s.screen !== 'listening') return s
      const back = s.listening?.returnTo
      const resume = back === 'card' || back === 'agent' || back === 'item' ? back : null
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
      // F21-1: язык из снимка — до первого hello, иначе старт и OFFLINE идут на языке сборки.
      if (p.data.status?.lang) setLang(p.data.status.lang)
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
  if (!c) return null
  // Карточка дела: смена вопроса агента тоже «другая карточка» для тапа.
  const ask = s.errandItem === null ? undefined : s.items.find((i) => i.id === s.errandItem)?.ask
  return ask === undefined ? replyKeyOf(c) : `${replyKeyOf(c)}\u0000${ask}`
}

export function reduce(state: AppState, event: AppEvent): { state: AppState; effects: Effect[] } {
  const effects: Effect[] = []
  let next = settle(step(state, event, effects))
  // Ждавший импортированный черновик открывается, как только очки вернулись на главный.
  if (next.screen === 'idle' && next.pendingDraft !== null)
    next = openDraft({ ...next, pendingDraft: null }, next.pendingDraft)
  // Карточка сменилась сама (THINKING, очередь, update) — тап ждёт защитный интервал.
  // Свайп и открытие по тапу — действие пользователя, он видел, что нажимает; skip (2×)
  // показывает следующую карточку сразу под пальцем, поэтому защита включается и там.
  // Из SENDING (отмена) защита нужна: человек не видел карточку, на которую вернулся.
  const byUser =
    event.kind === 'gesture' &&
    event.gesture !== 'double_tap' &&
    // «Позже» из меню действий (двойной тап + тап) — тот же skip: следующая карточка под пальцем ждёт защиту.
    !(event.gesture === 'tap' && menuOpen(state)) &&
    state.screen !== 'sending' &&
    state.screen !== 'item' // карточку дела юзер ещё не читал
  if (shown(next) !== null && shown(next) !== shown(state))
    next = { ...next, guardMs: byUser ? APPROVE_GUARD_MS : 0 }
  // restored сам читает снимок: писать его обратно незачем.
  if (
    event.kind !== 'restored' &&
    (next.queue !== state.queue ||
      next.token !== state.token ||
      next.status?.lang !== state.status?.lang)
  ) {
    effects.push({ kind: 'persist' })
  }
  return { state: next, effects }
}
