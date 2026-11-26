import { now as clockNow } from '../lib/clock'
import type { AgentTile, Card, Item, Receipt, Status } from '../api/types'

const MIN = 60_000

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
    id: 'seed-amal-meeting',
    created_at: ago(0),
    from: 'Amal',
    incoming: 'Давай в четверг созвонимся по пилоту?\nУдобно в 15:00.',
    gist: 'Asks to meet Thursday at 3 pm to go over the pitch deck',
    proposal: 'Reply + add to calendar',
    preview: 'Yes, Thursday 15:00 works. Sent you an invite.',
    actions: [
      {
        kind: 'tg.send_message',
        chat_id: '100200300',
        chat_title: 'Amal',
        text: 'Yes, Thursday 15:00 works. Sent you an invite.',
        reply_to: 4211,
      },
      {
        kind: 'cal.create_event',
        title: 'Pitch deck review with Amal',
        start: ahead(7 * 24 * 60),
        end: ahead(7 * 24 * 60 + 60),
        attendees: ['Amal'],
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
      gist: 'Photo + caption: "is this the right contract?"',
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
  ]

  /** Голосовая команда демо-пути (S4): две карточки двум людям. */
  const commands: Card[] = [
    {
      ...base,
      source: 'command',
      id: 'seed-cmd-amal',
      created_at: ago(0),
      from: 'Amal',
      gist: 'You asked: send Amal the repo link',
      proposal: 'Send repo link to Amal',
      preview: 'Here is the repo\nhttps://example.com/nod',
      actions: [
        {
          kind: 'tg.send_link',
          chat_id: '100200300',
          chat_title: 'Amal',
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
    integrations: { telegram: 'ok', calendar: 'ok', stt: 'ok' },
  }

  /** Resume после паузы (решение 26.11): карточка «Пока был на паузе…», без действий. */
  const catchUp: Card = {
    ...base,
    source: 'catch_up',
    id: 'seed-catch-up',
    created_at: ago(0),
    from: 'Helmi',
    gist: 'While paused: 7 messages',
    proposal: 'Go through them?',
    preview: 'Tap: read and sort them. Double tap: skip, nothing is read.',
    actions: [],
  }

  return {
    incoming,
    queue,
    commands,
    catchUp,
    status,
    incomingSteps: ['reading chat', 'checking calendar', 'drafting reply'],
    commandFrom: 'Voice command',
    commandSteps: ['transcribing', 'finding contacts'],
    editSteps: ['applying your edit'],
    pairing: { code: '482915', url: 'http://localhost:8787/pair' },
    failedReason: 'Telegram is unreachable',
    doneSummary: ['Reply sent to Madina'],
    editedReply: 'Works for me, but can we make it 30 minutes?',
    /** Сообщения серии `seed-composite`: по одному на новую карточку после Split. */
    splitGists: [
      'Asks to move the call to 6 pm',
      'Wants the agenda before the call',
      'Says thanks in advance',
    ],
    lookSteps: ['looking at the photo'],
    lookedReply: 'Yes, this is the right contract. Page 2 matches.',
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
      title: 'Встреча с Alina в субботу',
      with: 'Alina',
      line: 'Alina ответила — нужно твоё ок',
      state: 'needs_you',
      was: 'Ты просил договориться на субботу.',
      now: 'Alina предлагает субботу 14:00, но там спортзал. После 16:00 ты свободен.',
      ask: 'Предложить ей 16:30 и поставить в календарь?',
      card_id: 'seed-card-alina',
      updated_at: ago(3),
    },
    {
      id: 'seed-item-errands-acts',
      agent_id: 'errands',
      title: 'Акты от Client X',
      with: 'Client X',
      line: 'Написал в 11:30, пока не прочитали',
      state: 'waiting',
      was: 'Ты просил забрать акты за ноябрь.',
      now: 'Я написал им в 11:30. Пока не прочитали.',
      ask: 'Напомнить им сейчас?',
      updated_at: ago(95),
    },
    {
      id: 'seed-item-errands-invoice',
      agent_id: 'errands',
      title: 'Счёт от Amal',
      with: 'Amal',
      line: 'Отправлено в 10:01, Amal прочитал',
      state: 'done',
      was: 'Ты просил отправить Amal счёт.',
      now: 'Отправлено в 10:01. Amal прочитал.',
      receipt_id: 'seed-receipt-amal',
      updated_at: ago(300),
    },
    {
      id: 'seed-item-clients-contract',
      agent_id: 'clients',
      title: 'Договор для Rustam',
      with: 'Rustam',
      line: 'Rustam просит правки в пункте 4',
      state: 'needs_you',
      was: 'Ты отправил Rustam договор вчера.',
      now: 'Rustam просит убрать штраф в пункте 4 и ответить до пятницы.',
      ask: 'Ответить, что штраф уберём?',
      card_id: 'seed-card-rustam',
      updated_at: ago(12),
    },
    {
      id: 'seed-item-clients-invoice',
      agent_id: 'clients',
      title: 'Счёт для Madina',
      with: 'Madina',
      line: 'Не получилось отправить',
      state: 'failed',
      was: 'Ты просил выставить Madina счёт за октябрь.',
      now: 'Не получилось отправить: Telegram не отвечает.',
      ask: 'Повторить отправку?',
      updated_at: ago(40),
    },
    {
      id: 'seed-item-pitcher-deck',
      agent_id: 'pitcher',
      title: 'Письма инвесторам',
      line: 'Готовлю список из пяти фондов',
      state: 'working',
      was: 'Ты просил найти фонды для раунда.',
      now: 'Нашёл три фонда из пяти. Ищу контакты.',
      updated_at: ago(8),
    },
    {
      id: 'seed-item-pitcher-warm',
      agent_id: 'pitcher',
      title: 'Знакомство с Dilnoza',
      with: 'Dilnoza',
      line: 'Написал вчера, пока не ответила',
      state: 'waiting',
      was: 'Ты просил познакомиться с Dilnoza из фонда.',
      now: 'Я написал ей вчера в 18:20. Ответа пока нет.',
      ask: 'Напомнить ей сейчас?',
      updated_at: ago(1200),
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
      gist: 'Alina proposes Saturday 14:00, you have the gym then',
      proposal: 'Offer 16:30',
      preview: 'Saturday after 16:00 works better for me. How about 16:30?',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '300100',
          chat_title: 'Alina',
          text: 'Saturday after 16:00 works better for me. How about 16:30?',
        },
      ],
    },
    {
      ...base,
      id: 'seed-card-rustam',
      agent_id: 'clients',
      created_at: ago(12),
      from: 'Rustam',
      gist: 'Rustam asks to drop the penalty in clause 4',
      proposal: 'Agree to drop it',
      preview: 'Okay, we drop the penalty in clause 4. I will send the new version today.',
      actions: [
        {
          kind: 'tg.send_message',
          chat_id: '200100',
          chat_title: 'Rustam',
          text: 'Okay, we drop the penalty in clause 4. I will send the new version today.',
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
      name: 'Входящие',
      icon_key: 'inbox',
      line: 'Amal ждёт ответа',
      needs_you: seed(now).queue.length,
    },
    {
      id: 'errands',
      name: 'Поручения',
      icon_key: 'errands',
      line: 'Alina ответила — нужно твоё ок',
      needs_you: need('errands'),
    },
    {
      id: 'clients',
      name: 'Клиенты',
      icon_key: 'clients',
      line: 'Rustam просит правки в договоре',
      needs_you: need('clients'),
    },
    {
      id: 'pitcher',
      name: 'Питчер',
      icon_key: 'pitcher',
      line: 'Готовлю список фондов',
      needs_you: need('pitcher'),
    },
    {
      id: 'digest',
      name: 'Дайджест',
      icon_key: 'digest',
      line: 'Всё спокойно',
      needs_you: 0,
      paused: true,
    },
  ]
}

/** Чеки mock (S8): по `receipt_id` дел. Текст — собственный исходящий текст юзера. */
export function seedReceipts(now: Date = clockNow()): Receipt[] {
  return [
    {
      id: 'seed-receipt-amal',
      card_id: 'seed-card-amal-invoice',
      kind: 'tg.message',
      target: 'Amal',
      at: new Date(now.getTime() - 300 * MIN).toISOString(),
      text: 'Amal, счёт за ноябрь отправил на почту. Если что-то не сходится, напиши, поправлю сегодня.',
      ref: '48213',
      read: true,
    },
  ]
}
