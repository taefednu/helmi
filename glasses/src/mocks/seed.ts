import { now as clockNow } from '../lib/clock'
import { getLang } from '../copy'
import type { AgentDraft, AgentTile, Card, Item, Receipt, Status } from '../api/types'

const MIN = 60_000

/** Язык видимых текстов mock: те же VITE_NOD_LANG, что у `copy`, чтобы экран не был смешанным. */
const pick = <T>(ru: T, en: T): T => (getLang() === 'ru' ? ru : en)

/** Питч на ~3 минуты для S14 (суфлёр): несколько кусков по ≤ 280 символов. */
const PITCH_RU =
  'Добрый день. Меня зовут Илиан, и мы делаем персональных ИИ-агентов, которыми управляют с умных очков. ' +
  'Сегодня люди тонут в чатах: ответ нужен каждые пять минут, а руки заняты. Агент читает переписку и готовит ответ, ' +
  'а человеку остаётся один тап в очках, чтобы подтвердить. Ничего не уходит без этого тапа. ' +
  'За месяц пилота наши пользователи сэкономили в среднем по два часа в день. Мы просим у фонда раунд на запуск в Узбекистане и Казахстане. ' +
  'Деньги пойдут на команду и на подключение первых тысячи клиентов. Спасибо, готов к вопросам.'
const PITCH_EN =
  'Good afternoon. My name is Ilian, and we build personal AI agents controlled from smart glasses. ' +
  'Today people drown in chats: a reply is needed every five minutes while their hands are busy. The agent reads the conversation and drafts a reply, ' +
  'and all the person does is tap once in the glasses to confirm. Nothing goes out without that tap. ' +
  'Over a month of the pilot our users saved two hours a day on average. We ask the fund for a round to launch in Uzbekistan and Kazakhstan. ' +
  'The money goes to the team and to onboarding the first thousand customers. Thank you, I am ready for questions.'

/** Длинное входящее (10+ строк очков): S2 показывает начало и «… ещё N строк», свайп листает. */
const LONG_INCOMING =
  'Привет! Нужен подробный статус по пилоту до пятницы.\n' +
  'Что уже работает, чего не хватает и какие риски?\n' +
  'Ещё нужна дата, когда можно показать это клиенту.\n' +
  'Пришли одним сообщением, я перешлю команде. Спасибо!'

/** 600 символов (кириллица + латиница): ответ, который не влезает на один экран очков и листается. */
const LONG_REPLY =
  'Алина, привет! Коротко по пилоту: интеграцию с Telegram закончили, голосовые команды работают, ' +
  'карточки подтверждаются тапом в очках. Осталось три вещи: календарь (Google Calendar OAuth), ' +
  'проверка на живом аккаунте и запись демо. Pilot status: the backend is green, the glasses plugin ' +
  'passes all tests, the simulator shows every screen. Risks: Telegram rate limits and the ' +
  'microphone permission on the phone. Next step is the dry run on Friday at 15:00, I will send ' +
  'the agenda and the link to the build in the morning. Если что-то изменится, напишу сразу.'

/** Сид режима mock: время относительно config.demoNow (через lib/clock), тексты карточек — данные, не UI-копирайт. */
export function seed(now: Date = clockNow()) {
  const ago = (min: number) => new Date(now.getTime() - min * MIN).toISOString()
  const ahead = (min: number) => new Date(now.getTime() + min * MIN).toISOString()
  const base = { version: 1, status: 'pending', source: 'incoming' } as const

  /** S1 демо-пути: приходит по сценарию через ~3 с после connect. */
  const incoming: Card = {
    ...base,
    id: 'seed-sam-meeting',
    created_at: ago(0),
    from: 'Sam',
    incoming: 'Давай в четверг созвонимся по пилоту?\nУдобно в 15:00.',
    gist: pick(
      'Просит встретиться в четверг в 15:00 и разобрать питч-дек',
      'Asks to meet Thursday at 3 pm to go over the pitch deck',
    ),
    proposal: pick('Ответить и добавить в календарь', 'Reply + add to calendar'),
    preview: pick(
      'Да, в четверг в 15:00 удобно. Отправил тебе приглашение.',
      'Yes, Thursday 15:00 works. Sent you an invite.',
    ),
    actions: [
      {
        kind: 'tg.send_message',
        chat_id: '100200300',
        chat_title: 'Sam',
        text: pick(
          'Да, в четверг в 15:00 удобно. Отправил тебе приглашение.',
          'Yes, Thursday 15:00 works. Sent you an invite.',
        ),
        reply_to: 4211,
      },
      {
        kind: 'cal.create_event',
        title: pick('Разбор питч-дека с Sam', 'Pitch deck review with Sam'),
        start: ahead(7 * 24 * 60),
        end: ahead(7 * 24 * 60 + 60),
        attendees: ['Sam'],
      },
    ],
  }

  /** Стартовая очередь: голосовое (демо-путь) и намеренно неудобные карточки. */
  const queue: Card[] = [
    {
      ...base,
      id: 'seed-voice-rustam',
      has_voice: true,
      created_at: ago(4),
      from: 'Rustam',
      gist: 'Voice 0:58: launch moved to Friday, asks to send the deck by noon',
      proposal: 'Reply: will send by noon',
      preview: 'Friday works. I will send the deck before noon.',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200100',
          chat_title: 'Rustam',
          text: 'Friday works. I will send the deck before noon.',
        },
      ],
    },
    {
      ...base,
      id: 'seed-long-name',
      created_at: ago(9),
      from: 'Farrukhbek Ismoilkhujaev',
      gist: 'Asks for the October invoice and the new bank details',
      proposal: 'Send invoice link',
      preview: 'Here is the October invoice\nhttps://example.com/invoices/2026-10',
      actions: [
        {
          kind: 'tg.send_link',
          chat_id: '200200',
          chat_title: 'Farrukhbek Ismoilkhujaev',
          url: 'https://example.com/invoices/2026-10',
          text: 'Here is the October invoice',
        },
      ],
    },
    {
      ...base,
      id: 'seed-group',
      created_at: ago(12),
      from: 'Dev chat (group)',
      gist: 'Igor asks who deploys tonight; two people already said they are busy',
      proposal: 'Reply: I can deploy',
      preview: 'I can deploy tonight after 21:00.',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '-100300',
          chat_title: 'Dev chat',
          text: 'I can deploy tonight after 21:00.',
          reply_to: 977,
        },
      ],
    },
    {
      ...base,
      id: 'seed-long-reply',
      long: true, // длиннее 3 строк колонки: тап открывает «Показать целиком»
      created_at: ago(7),
      from: 'Alina',
      incoming: LONG_INCOMING,
      gist: 'Asks for a detailed status of the pilot and the next steps',
      proposal: 'Reply: full status',
      preview: LONG_REPLY,
      actions: [
        { kind: 'tg.send_message', chat_id: '200300', chat_title: 'Alina', text: LONG_REPLY },
      ],
    },
    {
      ...base,
      id: 'seed-emoji',
      created_at: ago(15),
      from: 'Dilnoza',
      gist: 'Reacted with fire and clapping emoji',
      proposal: 'Reply with 🙏',
      preview: '🙏',
      actions: [{ kind: 'tg.send_message', chat_id: '200400', chat_title: 'Dilnoza', text: '🙏' }],
    },
    {
      ...base,
      id: 'seed-uzbek',
      created_at: ago(20),
      from: 'Jasur aka',
      // F33: переписка на узбекском — перевод входящего и перевод черновика для юзера (уходит только оригинал)
      thread_lang: 'uz',
      translation: pick('Завтра в 10 встретимся?', 'Shall we meet tomorrow at 10?'),
      reply_translation: pick('Да, завтра в 10 увидимся.', 'Yes, see you tomorrow at 10.'),
      gist: "Ertaga soat 10 da uchrashamizmi, deb so'ramoqda",
      proposal: 'Reply: confirm 10:00',
      preview: "Ha, ertaga soat 10 da ko'rishamiz.",
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200500',
          chat_title: 'Jasur aka',
          text: "Ha, ertaga soat 10 da ko'rishamiz.",
        },
      ],
    },
    {
      ...base,
      id: 'seed-composite',
      created_at: ago(26),
      parts: 3, // серия из трёх сообщений: в меню есть «Split»
      from: 'Madina',
      gist: 'Asks to move the call to 6 pm and to send the agenda before it',
      proposal: 'Reply + send agenda link',
      preview: 'Moved to 18:00. Agenda: https://example.com/agenda',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200600',
          chat_title: 'Madina',
          text: 'Moved to 18:00.',
        },
        {
          kind: 'tg.send_link',
          chat_id: '200600',
          chat_title: 'Madina',
          url: 'https://example.com/agenda',
          text: 'Agenda',
        },
      ],
    },
    {
      ...base,
      id: 'seed-english',
      created_at: ago(31),
      from: 'Emily Carter',
      gist: 'Asks if you are free for a quick sync tomorrow morning',
      proposal: 'Reply: free at 10:00',
      preview: "Sure, I'm free at 10:00 tomorrow. Does that work?",
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200700',
          chat_title: 'Emily Carter',
          text: "Sure, I'm free at 10:00 tomorrow. Does that work?",
        },
      ],
    },
    // Карточка с фото в серии: в меню есть «Show photo to AI» (CP1 1.6).
    {
      ...base,
      id: 'seed-photo',
      created_at: ago(40),
      from: 'Dilshod',
      gist: pick(
        'Фото с подписью: «это тот договор?»',
        'Photo + caption: "is this the right contract?"',
      ),
      proposal: 'Reply: will check',
      preview: 'Got it, I will check and get back to you.',
      has_photo: true,
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200900',
          chat_title: 'Dilshod',
          text: 'Got it, I will check and get back to you.',
        },
      ],
    },
    {
      ...base,
      id: 'seed-card-sam-question',
      created_at: ago(20),
      from: 'Sam',
      gist: pick('Sam спрашивает про счёт за ноябрь', 'Sam asks about the November invoice'),
      proposal: pick('Ответить сегодня', 'Reply today'),
      preview: pick('Счёт пришлю сегодня до вечера.', 'I will send the invoice by tonight.'),
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '100100',
          chat_title: 'Sam',
          text: pick('Счёт пришлю сегодня до вечера.', 'I will send the invoice by tonight.'),
        },
      ],
    },
  ]

  /** Голосовая команда демо-пути (S4): две карточки двум людям. */
  const commands: Card[] = [
    {
      ...base,
      source: 'command',
      id: 'seed-cmd-sam',
      created_at: ago(0),
      from: 'Sam',
      gist: 'You asked: send Sam the repo link',
      proposal: 'Send repo link to Sam',
      preview: 'Here is the repo\nhttps://example.com/nod',
      actions: [
        {
          kind: 'tg.send_link',
          chat_id: '100200300',
          chat_title: 'Sam',
          url: 'https://example.com/nod',
          text: 'Here is the repo',
        },
      ],
    },
    {
      ...base,
      source: 'command',
      id: 'seed-cmd-igor',
      created_at: ago(0),
      from: 'Igor',
      gist: 'You asked: remind Igor about the call at 8',
      proposal: 'Remind Igor: call at 8',
      preview: 'Reminder: our call is at 8 pm.',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200800',
          chat_title: 'Igor',
          text: 'Reminder: our call is at 8 pm.',
        },
      ],
    },
  ]

  const status: Status = {
    agent: 'live',
    mode: 'mock',
    waiting: queue.length,
    done_today: 0,
    incoming: 0,
    hidden_today: 37,
    integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
  }

  /** Что откроется после тапа по «Разобрать?»: сервер читает пропущенное и присылает эти карточки. */
  const catchUpReview = queue.slice(0, 7)

  /** Resume после паузы (решение 26.11): карточка «Пока был на паузе…», без действий. */
  const catchUp: Card = {
    ...base,
    source: 'catch_up',
    id: 'seed-catch-up',
    created_at: ago(60), // старше пришедших за паузу: в очереди стоит первой
    from: 'Helmi',
    gist: pick(
      `Пока «Входящие» были на паузе, пришло ${catchUpReview.length} сообщений.`,
      `While Inbox was paused, ${catchUpReview.length} messages came in.`,
    ),
    proposal: pick('Разобрать их?', 'Go through them?'),
    preview: pick(
      'Тап — прочитать и разобрать. Двойной тап — пропустить, ничего не читается.',
      'Tap: read and sort them. Double tap: skip, nothing is read.',
    ),
    actions: [],
  }

  return {
    incoming,
    queue,
    commands,
    catchUp,
    catchUpReview,
    status,
    incomingSteps: pick(
      ['читаю чат', 'смотрю календарь', 'пишу ответ'],
      ['reading chat', 'checking calendar', 'drafting reply'],
    ),
    commandFrom: pick('Голосовая команда', 'Voice command'),
    commandSteps: pick(['расшифровываю', 'ищу контакты'], ['transcribing', 'finding contacts']),
    editSteps: pick(['применяю правку'], ['applying your edit']),
    pairing: { code: '482915', url: '/pair' },
    failedReason: pick('Telegram не отвечает', 'Telegram is unreachable'),
    doneSummary: pick(['Ответ отправлен Madina'], ['Reply sent to Madina']),
    editedReply: pick(
      'Мне подходит, но давай на 30 минут?',
      'Works for me, but can we make it 30 minutes?',
    ),
    /** Сообщения серии `seed-composite`: по одному на новую карточку после Split. */
    splitGists: pick(
      ['Просит перенести звонок на 18:00', 'Хочет повестку до звонка', 'Заранее благодарит'],
      [
        'Asks to move the call to 6 pm',
        'Wants the agenda before the call',
        'Says thanks in advance',
      ],
    ),
    lookSteps: pick(['смотрю фото'], ['looking at the photo']),
    lookedReply: pick(
      'Да, это тот договор. Страница 2 совпадает.',
      'Yes, this is the right contract. Page 2 matches.',
    ),
  }
}

/** Крайние случаи для тестов: пустая очередь и N карточек. */
export const edgeCases = {
  emptyQueue: [] as Card[],
  manyCards(n = 50, now?: Date): Card[] {
    const q = seed(now).queue
    return Array.from({ length: n }, (_, i) => {
      const c = q[i % q.length]
      if (!c) throw new Error('seed queue is empty')
      return { ...c, id: `${c.id}-${i}` }
    })
  },
}

/**
 * Дела агентов для S6/S7 (CP1.5, только моки): errands, clients, pitcher. Тексты — данные, не UI-копирайт.
 * Первые три — `docs/product/fixtures/item.json`. Время относительно `now` (по умолчанию config.demoNow).
 */
export function seedItems(now: Date = clockNow()): Item[] {
  const ago = (min: number) => new Date(now.getTime() - min * MIN).toISOString()
  return [
    {
      id: 'seed-item-errands-alina',
      agent_id: 'errands',
      title: pick('Встреча с Alina в субботу', 'Meet Alina on Saturday'),
      with: 'Alina',
      line: pick('Alina ответила — нужно твоё ок', 'Alina replied — needs your OK'),
      state: 'needs_you',
      was: pick('Ты просил договориться на субботу.', 'You asked me to agree on Saturday.'),
      now: pick(
        'Alina предлагает субботу 14:00, но там спортзал. После 16:00 ты свободен.',
        'Alina suggests Saturday 14:00, but you have the gym then. You are free after 16:00.',
      ),
      ask: pick(
        'Предложить 16:30 и поставить в календарь?',
        'Offer 16:30 and add it to the calendar?',
      ),
      act: pick('Предложить 16:30', 'Offer 16:30'), // коротко, как на refs/v4/item.png: все три пункта меню в строку
      card_id: 'seed-card-alina',
      updated_at: ago(3),
      // F23 / E2E-10: Входящие → Поручения → Календарь (конфликт с залом)
      chain_id: 'seed-chain-alina',
      chain_step: 3,
      handed_from_agent: 'inbox',
    },
    {
      id: 'seed-item-errands-acts',
      agent_id: 'errands',
      title: pick('Акты от Client X', 'Acts from Client X'),
      with: 'Client X',
      line: pick('Написал в 11:30, пока не прочитали', 'Wrote at 11:30, not read yet'),
      state: 'waiting',
      was: pick('Ты просил забрать акты за ноябрь.', 'You asked me to collect the November acts.'),
      now: pick('Я написал им в 11:30. Пока не прочитали.', 'I wrote them at 11:30. Not read yet.'),
      ask: pick('Напомнить им сейчас?', 'Remind them now?'),
      act: pick('Напомнить', 'Remind'),
      updated_at: ago(95),
    },
    {
      id: 'seed-item-errands-invoice',
      agent_id: 'errands',
      title: pick('Счёт от Sam', 'Invoice for Sam'),
      with: 'Sam',
      line: pick('Отправлено в 10:01, Sam прочитал', 'Sent at 10:01, Sam read it'),
      state: 'done',
      was: pick('Ты просил отправить Sam счёт.', 'You asked me to send Sam the invoice.'),
      now: pick('Отправлено в 10:01. Sam прочитал.', 'Sent at 10:01. Sam read it.'),
      receipt_id: 'seed-receipt-sam',
      updated_at: ago(300),
    },
    {
      id: 'seed-item-clients-contract',
      agent_id: 'clients',
      title: pick('Договор для Rustam', 'Contract for Rustam'),
      with: 'Rustam',
      line: pick('Rustam просит правки в пункте 4', 'Rustam asks for edits in clause 4'),
      state: 'needs_you',
      was: pick('Ты отправил Rustam договор вчера.', 'You sent Rustam the contract yesterday.'),
      now: pick(
        'Rustam просит убрать штраф в пункте 4 и ответить до пятницы.',
        'Rustam asks to drop the penalty in clause 4 and to reply by Friday.',
      ),
      ask: pick('Ответить, что штраф уберём?', 'Reply that we drop the penalty?'),
      act: pick('Ответить', 'Reply'),
      card_id: 'seed-card-rustam',
      updated_at: ago(12),
    },
    {
      id: 'seed-item-clients-invoice',
      agent_id: 'clients',
      title: pick('Счёт для Madina', 'Invoice for Madina'),
      with: 'Madina',
      line: pick('Не получилось отправить', 'Could not send'),
      state: 'failed',
      was: pick(
        'Ты просил выставить Madina счёт за октябрь.',
        'You asked me to invoice Madina for October.',
      ),
      now: pick(
        'Не получилось отправить: Telegram не отвечает.',
        'Could not send: Telegram is not responding.',
      ),
      ask: pick('Повторить отправку?', 'Retry sending?'),
      act: pick('Повторить', 'Retry'),
      updated_at: ago(40),
    },
    {
      id: 'seed-item-pitcher-deck',
      agent_id: 'pitcher',
      title: pick('Письма инвесторам', 'Letters to investors'),
      line: pick('Готовлю список из пяти фондов', 'Preparing a list of five funds'),
      state: 'working',
      was: pick('Ты просил найти фонды для раунда.', 'You asked me to find funds for the round.'),
      now: pick(
        'Нашёл три фонда из пяти. Ищу контакты.',
        'Found three funds out of five. Looking for contacts.',
      ),
      updated_at: ago(8),
    },
    {
      id: 'seed-item-pitcher-warm',
      agent_id: 'pitcher',
      title: pick('Знакомство с Dilnoza', 'Intro to Dilnoza'),
      with: 'Dilnoza',
      line: pick('Написал вчера, пока не ответила', 'Wrote yesterday, no reply yet'),
      state: 'waiting',
      was: pick(
        'Ты просил познакомиться с Dilnoza из фонда.',
        'You asked me to get to know Dilnoza from the fund.',
      ),
      now: pick(
        'Я написал ей вчера в 18:20. Ответа пока нет.',
        'I wrote her yesterday at 18:20. No reply yet.',
      ),
      ask: pick('Напомнить ей сейчас?', 'Remind her now?'),
      act: pick('Напомнить', 'Remind'),
      updated_at: ago(1200),
    },
    {
      id: 'seed-item-pitcher-pitch',
      agent_id: 'pitcher',
      title: pick('Питч для фонда', 'Pitch for the fund'),
      with: pick('завтра 11:00', 'tomorrow 11:00'),
      line: pick('Текст на три минуты, готов', 'Three-minute text, ready'),
      state: 'done',
      was: pick('Ты просил подготовить питч к встрече.', 'You asked me to prepare a pitch.'),
      now: pick(PITCH_RU, PITCH_EN),
      updated_at: ago(30),
    },
    {
      id: 'seed-item-digest-news',
      agent_id: 'digest',
      title: pick('Новости по рынку', 'Market news'),
      line: pick('Три важных за ночь', 'Three important overnight'),
      state: 'done',
      was: pick('Ты просил собирать новости.', 'You asked me to gather news.'),
      now: pick('Собрал три новости по рынку.', 'Gathered three market news items.'),
      updated_at: ago(500),
    },
    {
      id: 'seed-item-digest-calendar',
      agent_id: 'digest',
      title: pick('Календарь на неделю', 'Calendar for the week'),
      line: pick('Пять встреч, одна новая', 'Five meetings, one new'),
      state: 'done',
      was: pick('Ты просил обзор недели.', 'You asked for a weekly overview.'),
      now: pick('На неделе пять встреч.', 'Five meetings this week.'),
      updated_at: ago(520),
    },
    {
      id: 'seed-item-digest-chats',
      agent_id: 'digest',
      title: pick('Непрочитанные чаты', 'Unread chats'),
      line: pick('Двенадцать за сутки', 'Twelve in a day'),
      state: 'waiting',
      was: pick('Ты просил сводку чатов.', 'You asked for a chat summary.'),
      now: pick('Готовлю сводку по чатам.', 'Preparing the chat summary.'),
      updated_at: ago(60),
    },
  ]
}

/**
 * Черновики агентов (не Входящих) для S7: `card_id` дел needs_you из seedItems. Тап по ★ в S7 ведёт
 * в подтверждение этой карточки. Не входят в `seed().queue` (экран Входящих их не листает).
 */
export function seedAgentCards(now: Date = clockNow()): Card[] {
  const ago = (min: number) => new Date(now.getTime() - min * MIN).toISOString()
  const base = { version: 1, status: 'pending', source: 'incoming' } as const
  return [
    {
      ...base,
      id: 'seed-card-alina',
      agent_id: 'errands',
      created_at: ago(3),
      from: 'Alina',
      gist: pick(
        'Alina предлагает субботу 14:00, но там спортзал',
        'Alina proposes Saturday 14:00, you have the gym then',
      ),
      proposal: pick('Предложить 16:30', 'Offer 16:30'),
      preview: pick(
        'В субботу мне удобнее после 16:00. Как насчёт 16:30?',
        'Saturday after 16:00 works better for me. How about 16:30?',
      ),
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '300100',
          chat_title: 'Alina',
          text: pick(
            'В субботу мне удобнее после 16:00. Как насчёт 16:30?',
            'Saturday after 16:00 works better for me. How about 16:30?',
          ),
        },
      ],
    },
    {
      ...base,
      id: 'seed-card-rustam',
      agent_id: 'clients',
      created_at: ago(12),
      from: 'Rustam',
      gist: pick(
        'Rustam просит убрать штраф в пункте 4',
        'Rustam asks to drop the penalty in clause 4',
      ),
      proposal: pick('Согласиться убрать', 'Agree to drop it'),
      preview: pick(
        'Хорошо, штраф в пункте 4 убираем. Новую версию пришлю сегодня.',
        'Okay, we drop the penalty in clause 4. I will send the new version today.',
      ),
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200100',
          chat_title: 'Rustam',
          text: pick(
            'Хорошо, штраф в пункте 4 убираем. Новую версию пришлю сегодня.',
            'Okay, we drop the penalty in clause 4. I will send the new version today.',
          ),
        },
      ],
    },
    {
      ...base,
      id: 'seed-card-digest',
      agent_id: 'digest',
      created_at: ago(20),
      from: pick('Команда проекта', 'Project team'),
      gist: pick(
        'Команда проекта: решили сдвинуть релиз на пятницу. Тебя ждут: 1',
        'Project team: release moved to Friday. Waiting for you: 1',
      ),
      proposal: pick('Ответить в группе', 'Reply in the group'),
      preview: pick('Пятница подходит.', 'Friday works for me.'),
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '-100500',
          chat_title: pick('Команда проекта', 'Project team'),
          text: pick('Пятница подходит.', 'Friday works for me.'),
        },
      ],
    },
  ]
}

/**
 * Плитки S1 в режиме mock (5 агентов: три плитки и «Ещё 2»). Тексты — данные, как их отдал бы бэкенд.
 * `needs_you` у Входящих — число карточек seed().queue, у остальных — дела needs_you из seedItems.
 */
export function seedAgents(now: Date = clockNow()): AgentTile[] {
  const items = seedItems(now)
  const need = (id: string): number =>
    items.filter((i) => i.agent_id === id && (i.state === 'needs_you' || i.state === 'failed'))
      .length
  return [
    {
      id: 'inbox',
      name: pick('Входящие', 'Inbox'),
      icon_key: 'inbox',
      line: pick('Sam ждёт ответа', 'Sam is waiting for a reply'),
      needs_you: seed(now).queue.length,
    },
    {
      id: 'errands',
      name: pick('Поручения', 'Errands'),
      icon_key: 'errands',
      line: pick('Alina ответила — нужно твоё ок', 'Alina replied — needs your OK'),
      needs_you: need('errands'),
    },
    {
      id: 'clients',
      name: pick('Клиенты', 'Clients'),
      icon_key: 'clients',
      line: pick('Rustam просит правки в договоре', 'Rustam asks for contract edits'),
      needs_you: need('clients'),
    },
    {
      id: 'pitcher',
      name: pick('Питчер', 'Pitcher'),
      icon_key: 'pitcher',
      line: pick('Готовлю список фондов', 'Preparing a list of funds'),
      needs_you: need('pitcher'),
      display_mode: 'prompter',
    },
    {
      id: 'digest',
      name: pick('Дайджест', 'Digest'),
      icon_key: 'digest',
      line: pick('Sam ждёт счёт', 'Sam waits for the invoice'),
      needs_you: 1,
      paused: true,
      display_mode: 'compact',
    },
  ]
}

/** Чеки mock (S8): по `receipt_id` дел. Текст — собственный исходящий текст юзера. */
export function seedReceipts(now: Date = clockNow()): Receipt[] {
  return [
    {
      id: 'seed-receipt-sam',
      card_id: 'seed-card-sam-invoice',
      kind: 'tg.message',
      target: 'Sam',
      at: new Date(now.getTime() - 300 * MIN).toISOString(),
      text: pick(
        'Sam, счёт за ноябрь отправил на почту. Если что-то не сходится, напиши, поправлю сегодня.',
        'Sam, I sent the November invoice to your email. If something does not add up, tell me and I will fix it today.',
      ),
      ref: '48213',
      read: true,
    },
  ]
}

/** Черновик агента для mock (S11): один и тот же на любую фразу. Пересказ — данные, как его отдал бы бэкенд. */
export function seedAgentDraft(
  trialError?: NonNullable<AgentDraft['trial_error']>,
): AgentDraft & { draft_id: string } {
  return {
    draft_id: 'seed-draft',
    spec: {
      name: pick('Клиенты', 'Clients'),
      icon_key: 'clients',
      scope: { kind: 'all_private', chat_ids: [], chat_names: [], topic: '' },
      triggers: ['message'],
      instruction: pick(
        'Отвечай клиентам про цены и сроки, сначала показывая мне черновик.',
        'Answer clients about prices and deadlines, showing me the draft first.',
      ),
      rules: [],
      allowed_actions: ['reply'],
      when_to_call: pick(
        'Жалобы и спорное — сразу мне.',
        'Complaints and disputes: straight to me.',
      ),
      display_mode: 'cards',
      access: [],
    },
    understood: {
      where: pick('Слежу за чатами из папки «Работа».', 'I watch the chats in the Work folder.'),
      does: pick(
        'Отвечаю про цены и сроки, показав тебе.',
        'I answer on prices and dates, showing you.',
      ),
      calls: pick('Жалобы и спорное — сразу тебе.', 'Complaints and disputes: straight to you.'),
    },
    assumed: ['scope'],
    questions: [],
    // пробный прогон по последним сообщениям (не «вчера») либо причина, почему его нет (F30-4)
    ...(trialError ? { trial_error: trialError } : { trial: { count: 4, scanned: 20 } }),
  }
}

/** Вторая строка S12 в mock: что агент «запомнил» (≤ 46). */
export const seedEditToast = (): string =>
  pick('Писать сухо, без извинений', 'Write dry, no apologies')
