import { z } from 'zod'

export const CardStatus = z.enum([
  'thinking',
  'pending',
  'approved',
  'executing',
  'done',
  'failed',
  'skipped',
  'expired',
])

export const Action = z.discriminatedUnion('kind', [
  z.object({
    kind: z.literal('tg.send_message'),
    chat_id: z.string(),
    chat_title: z.string(),
    text: z.string(),
    reply_to: z.number().int().optional(),
  }),
  z.object({
    kind: z.literal('tg.send_link'),
    chat_id: z.string(),
    chat_title: z.string(),
    url: z.string(),
    text: z.string().optional(),
  }),
  z.object({
    kind: z.literal('cal.create_event'),
    title: z.string(),
    start: z.string(),
    end: z.string(),
    attendees: z.array(z.string()).optional(),
  }),
  z.object({
    kind: z.literal('gmail.send'),
    message_id: z.string(),
    to_name: z.string(),
    to_email: z.string(),
    text: z.string(),
  }),
  z.object({ kind: z.literal('reminder.create'), text: z.string(), at: z.string() }),
])

export const Card = z.object({
  id: z.string(),
  agent_id: z.string().optional(), // чей черновик: нет поля = 'inbox'; очки ведут карточку в экран этого агента
  version: z.number().int().min(1),
  status: CardStatus,
  created_at: z.string(),
  pending_at: z.string().optional(),
  source: z.enum(['incoming', 'command', 'proactive', 'catch_up']),
  from: z.string().max(24),
  gist: z.string().max(90),
  proposal: z.string().max(40),
  preview: z.string().max(4096), // v2: целиком (лимит Telegram), очки листают
  actions: z.array(Action),
  queue_pos: z.number().int().optional(),
  queue_total: z.number().int().optional(),
  undo_ms: z.number().int().min(0).optional(),
  has_photo: z.literal(true).optional(),
  has_voice: z.literal(true).optional(), // в серии было голосовое (метка в строке who)
  parts: z.number().int().min(1).optional(), // сообщений в серии; нет = 1; Split при ≥ 2
  incoming: z.string().optional(), // сырой текст входящей серии (только память бэкенда); нет → очки показывают gist
  // F33: перевод входящего на ui_lang (только при need_translation) и перевод черновика для юзера; уходит только оригинал
  translation: z.string().optional(),
  reply_translation: z.string().optional(),
  thread_lang: z.string().optional(), // код языка переписки (ru/en/uz/…): подпись «Перевод с …»
  long: z.boolean().optional(), // черновик не влезает в 3 строки колонки: тап открывает «Показать целиком» (бэкенд)
})

export const ItemState = z.enum(['needs_you', 'working', 'waiting', 'done', 'failed'])

/** Дело агента: единица экранов S6 (список) и S7 (дело). Приходит в hello.items и item.upsert. */
export const Item = z.object({
  id: z.string(),
  agent_id: z.string(), // 'inbox' | 'errands' | id кастомного агента
  title: z.string().max(46),
  with: z.string().max(20).optional(), // с кем дело; шапка S7 «Агент · with»
  line: z.string().max(46),
  state: ItemState,
  was: z.string(),
  now: z.string(),
  ask: z.string().optional(),
  act: z.string().max(24).optional(), // короткая подпись пункта меню S7 (глагол); нет — общий глагол copy.agent.did.act
  card_id: z.string().optional(),
  receipt_id: z.string().optional(),
  updated_at: z.string(),
  // F23: дело пришло по цепочке агентов; chain_step — сколько агентов уже участвовало (Входящие = 1)
  chain_id: z.string().optional(),
  chain_step: z.number().int().optional(),
  handed_from_agent: z.string().optional(),
})

export const IconKey = z.enum([
  'inbox',
  'errands',
  'clients',
  'pitcher',
  'digest',
  'post',
  'calendar',
  'star',
  'generic',
])

export const DisplayMode = z.enum(['cards', 'compact', 'prompter'])

/** Плитка главного экрана S1 (F5). Иконки по сети не ходят: только `icon_key`. */
export const AgentTile = z.object({
  id: z.string(),
  name: z.string().max(20),
  icon_key: IconKey,
  line: z.string().max(46),
  needs_you: z.number().int().min(0),
  paused: z.literal(true).optional(),
  /** Вид дел агента (F14); нет поля = cards. */
  display_mode: DisplayMode.optional(),
  /** Ключ героя из persona (characters.md §3); нет = по типу агента. */
  character: z.string().optional(),
  /** persona.avatar как есть (F31b-1): герой или собранное лицо (`parts` → GET /api/characters/built.png). */
  avatar: z
    .object({
      kind: z.enum(['hero', 'built']),
      key: z.string().nullish(),
      parts: z.record(z.string(), z.union([z.string(), z.number()])).optional(),
      seed: z.number().optional(),
    })
    .passthrough()
    .optional(),
})

const Scope = z.object({
  kind: z.enum(['all_private', 'chats', 'topic']),
  chat_ids: z.array(z.string()),
  chat_names: z.array(z.string()),
  topic: z.string().max(60),
})

/** Анкета агента (F11-1): очкам нужны имя и то, что понял бэкенд; остальное едет в `agent.create` по draft_id. */
export const AgentSpec = z.object({
  name: z.string().max(20),
  icon_key: z.enum(['clients', 'pitcher', 'digest', 'post', 'calendar', 'star', 'generic']),
  scope: Scope,
  triggers: z.array(z.enum(['message', 'command', 'schedule'])),
  instruction: z.string().max(2000),
  rules: z.array(z.string().max(120)).max(10),
  allowed_actions: z.array(z.enum(['reply', 'fact'])),
  when_to_call: z.string().max(120),
  display_mode: DisplayMode,
  access: z.array(z.enum(['about', 'style', 'people', 'projects', 'agents'])),
})

/** Три строки S11, каждая ≤ 46 (glasses-ux-v2 §2). */
export const Understood = z.object({
  where: z.string().max(46),
  does: z.string().max(46),
  calls: z.string().max(92), // a prefix + the user's condition: S11 wraps it to 2 lines
})

export const DraftAssumed = z.enum([
  'scope',
  'triggers',
  'instruction',
  'allowed_actions',
  'when_to_call',
  'icon_key',
  'display_mode',
  'rules',
])

export const DraftAnswer = z.object({
  question: z.number().int(),
  option: z.number().int().nullable(),
})

export const AgentDraft = z.object({
  spec: AgentSpec,
  understood: Understood,
  assumed: z.array(DraftAssumed),
  questions: z.array(
    z.object({
      text: z.string().max(60),
      options: z.array(z.object({ label: z.string().max(20) }).passthrough()),
    }),
  ),
  // F30/F31b: персонаж агента (аватар-герой `avatar.key` из набора очков; `built` — сборный, картинки на очках нет)
  persona: z
    .object({
      avatar: z
        .object({
          kind: z.enum(['hero', 'built']),
          key: z.string().nullish(),
          // built: детали сборного аватара; очки отдают их бэкенду как есть (GET /api/characters/built.png)
          parts: z.record(z.string(), z.union([z.string(), z.number()])).optional(),
        })
        .passthrough(),
      temper: z.string().optional(),
    })
    .passthrough()
    .optional(),
  // Пробный прогон по последним сообщениям (не «вчера»): сколько раз агент сработал бы.
  trial: z
    // scanned: сколько последних сообщений просмотрел прогон («из 20 последних — сработал бы»)
    .object({ count: z.number().int().min(0), scanned: z.number().int().min(1).optional() })
    .passthrough()
    .optional(),
  // Прогон не сделан (F30-4): показать черновик можно, нанять нельзя. Ровно одно из `trial` / `trial_error`.
  trial_error: z.enum(['telegram_off', 'model', 'empty']).optional(),
  // Откуда черновик: 'import' — агент импортирован по ссылке с телефона, без диктовки на очках.
  origin: z.enum(['voice', 'import']).optional(),
})

/** Чек «что ушло» (S8): собственный исходящий текст юзера. */
export const Receipt = z.object({
  id: z.string(),
  card_id: z.string(),
  kind: z.enum(['tg.message', 'cal.event', 'mail.message']),
  target: z.string().max(24),
  at: z.string(),
  text: z.string().max(4096),
  ref: z.string(),
  read: z.boolean().optional(),
})

export const AgentStep = z.object({ card_id: z.string(), text: z.string().max(32) })

const Health = z.enum(['ok', 'down'])
export const Status = z.object({
  // 'resting' (F25): дневной лимит расхода исчерпан, S21.
  agent: z.enum(['live', 'paused', 'resting']),
  mode: z.enum(['mock', 'live', 'replay']),
  waiting: z.number().int(),
  done_today: z.number().int(),
  incoming: z.number().int(),
  incoming_from: z.string().max(24).optional(),
  // F2-11: сколько серий триаж скрыл сегодня; необязателен (старые снимки и бэкенд без поля = 0).
  hidden_today: z.number().int().min(0).optional(),
  // ai — движок агента (нет ключа Anthropic → down). Необязателен: старые снимки в localStorage его не имеют.
  // F21-1: язык интерфейса с телефона; необязателен (mock и старые снимки без него).
  lang: z.enum(['en', 'ru']).optional(),
  integrations: z.object({
    telegram: Health,
    calendar: Health,
    stt: Health,
    ai: Health.optional(),
  }),
})

export const ErrorCode = z.enum([
  'stale_card',
  'unknown_card',
  'bad_request',
  'unauthorized',
  'internal',
  'unknown_item',
  'unknown_agent',
  'unknown_draft',
  'trial_required',
])

/** Карточка, завершённая (done/failed) за последние NOD_RECENT_RESULT_MINUTES; приходит в hello. */
export const RecentResult = z.object({
  card_id: z.string(),
  ok: z.boolean(),
  summary: z.array(z.string()),
  error: z.string().max(80),
  version: z.number().int().min(1).optional(), // CP2: версия карточки для retry после переподключения
  retry: z.literal(true).optional(), // failed и повторяемо
})

const empty = z.object({})
const envelope = <T extends string, P extends z.ZodType>(type: T, payload: P) =>
  z.object({ type: z.literal(type), payload })

/** Сервер → клиент. */
export const ServerEvent = z.discriminatedUnion('type', [
  envelope(
    'hello',
    z.object({
      status: Status,
      queue: z.array(Card),
      recent: z.array(RecentResult),
      now: z.string(),
      agents: z.array(AgentTile).optional(),
      items: z.array(Item).optional(),
    }),
  ),
  envelope('status', Status),
  envelope('card.thinking', z.object({ card_id: z.string(), from: z.string() })),
  envelope('agent.step', AgentStep),
  envelope('card.new', Card),
  envelope('card.update', Card),
  envelope('agents', z.object({ agents: z.array(AgentTile) })),
  envelope('item.upsert', Item),
  // F23: передача дела между агентами — тост; line — готовая фраза бэкенда
  envelope(
    'agent.handoff',
    z.object({
      chain_id: z.string(),
      from: z.string(),
      to: z.string(),
      item_id: z.string(),
      line: z.string().max(46),
    }),
  ),
  // CP4: создание и правка агента голосом
  envelope('agent.draft', AgentDraft.extend({ draft_id: z.string() })),
  envelope('agent.created', z.object({ agent_id: z.string() })),
  envelope(
    'agent.edited',
    z.object({
      agent_id: z.string(),
      history_id: z.string(),
      toast: z.string().max(46),
      card_id: z.string().optional(),
    }),
  ),
  envelope(
    'card.done',
    z.object({
      card_id: z.string(),
      summary: z.array(z.string()),
      receipt_id: z.string().optional(),
    }),
  ),
  envelope(
    'card.failed',
    z.object({
      card_id: z.string(),
      error: z.string().max(80),
      retry: z.literal(true).optional(),
    }),
  ),
  envelope(
    'privacy.changed',
    z.object({ mode: z.enum(['all', 'all_except', 'only_selected', 'helmi_folder']) }),
  ),
  envelope('error', z.object({ code: ErrorCode, message: z.string() })),
  envelope('pong', empty),
])

/** Клиент → сервер (бинарный PCM-кадр идёт мимо JSON). */
export const ClientEvent = z.discriminatedUnion('type', [
  envelope(
    'card.decide',
    z.object({
      card_id: z.string(),
      decision: z.enum(['approve', 'skip', 'undo', 'split', 'retry']),
      version: z.number().int().min(1),
    }),
  ),
  envelope('card.look', z.object({ card_id: z.string(), version: z.number().int().min(1) })),
  envelope(
    'audio.start',
    z.object({
      purpose: z.enum(['command', 'edit', 'agent']),
      card_id: z.string().optional(),
      agent_id: z.string().optional(), // purpose 'agent': удержание внутри агента, «сказать иначе» для дела
      item_id: z.string().optional(),
      context: z.string().optional(), // purpose 'command': 'home' → создать агента, <agent_id> → править его
      sample_rate: z.literal(16000),
    }),
  ),
  envelope('chat.stop_reading', z.object({ card_id: z.string() })), // F27: «Больше не читать этот чат»
  envelope('item.act', z.object({ item_id: z.string() })),
  envelope('item.dismiss', z.object({ item_id: z.string() })),
  envelope(
    'agent.create',
    z.object({
      draft_id: z.string(),
      // F30: ответы на вопросы анкеты (S11'); option null = «пропустить». Нет = только значения по умолчанию.
      answers: z.array(DraftAnswer).optional(),
    }),
  ), // тап на S11
  envelope('client.state', z.object({ foreground: z.boolean() })),
  envelope('audio.end', empty),
  envelope('audio.cancel', empty),
  envelope('agent.set', z.object({ state: z.enum(['live', 'paused']) })),
  envelope('queue.clear', empty),
  envelope('ping', empty),
])

export const WsEvent = z.discriminatedUnion('type', [
  ...ServerEvent.options,
  ...ClientEvent.options,
])

/** REST-тела (не WS). */
export const PairStart = z.object({ pair_id: z.string(), code: z.string().regex(/^\d{6}$/) })
export const PluginSignin = z.object({ token: z.string().min(1) })
export const PairConfirmRequest = z.object({ code: z.string().regex(/^\d{6}$/) })
export const PairStatus = z.discriminatedUnion('status', [
  z.object({ status: z.literal('waiting') }),
  z.object({ status: z.literal('paired'), token: z.string() }),
])
export const DecideRequest = z.object({ version: z.number().int().min(1) })

export type CardStatus = z.infer<typeof CardStatus>
export type Action = z.infer<typeof Action>
export type Card = z.infer<typeof Card>
export type ItemState = z.infer<typeof ItemState>
export type Item = z.infer<typeof Item>
export type DisplayMode = z.infer<typeof DisplayMode>
export type AgentDraft = z.infer<typeof AgentDraft>
export type DraftAnswer = z.infer<typeof DraftAnswer>
export type AgentTile = z.infer<typeof AgentTile>
export type Receipt = z.infer<typeof Receipt>
export type AgentStep = z.infer<typeof AgentStep>
export type Status = z.infer<typeof Status>
export type ServerEvent = z.infer<typeof ServerEvent>
export type ClientEvent = z.infer<typeof ClientEvent>
export type WsEvent = z.infer<typeof WsEvent>

/** Текст `error` бэкенда, когда у карточки нет фото (gateway.PHOTO_UNAVAILABLE). */
export const PHOTO_UNAVAILABLE = 'Photo unavailable'
/** Текст `error`, когда Split недоступен: `parts` < 2, перезапуск бэкенда или пауза (gateway.SPLIT_UNAVAILABLE). */
export const SPLIT_UNAVAILABLE = 'Split unavailable'

/**
 * Причины `card.failed.error`: бэкенд шлёт кода нет, только готовую фразу на языке пользователя
 * (backend/nod/phrases.py, executor.py `_SEND_*`). Узнаём по устойчивому началу фразы, en и ru.
 * Ключ = `copy.failed.reasons[key]`.
 */
export const FAIL_SIGNS = [
  ['tgUnavailable', /^(Telegram unavailable|Telegram недоступен)$/],
  ['tgOff', /^(Telegram isn't connected|Telegram не подключён)$/],
  ['googleOff', /^(Google isn't connected|Google не подключён)$/],
  ['chatNotAllowed', /^(Chat not allowed|Чат не разрешён)$/],
  ['calFailed', /^(Calendar failed|Календарь не ответил)$/],
  ['notSupported', /^(Not supported|Не поддерживается)$/],
  ['sendFailed', /^(Couldn't send to|Не получилось отправить)/],
  ['sendUnsure', /^(Not sure it reached|Не знаю, ушло ли|Unknown result|Результат неизвестен)/],
  ['sentPart', /^(Sent part;|Часть отправлена;)/],
  ['aiOff', /^(Agent|Агент): (ai_off|telegram_off)$/],
  ['paused', /^(Agent|Агент): paused$/],
  ['aiDown', /^(Agent|Агент): (model_unavailable|model_error|refusal)$/],
  ['timeout', /^(Agent|Агент): timeout$/],
] as const
