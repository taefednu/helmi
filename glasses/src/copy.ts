import { BUDGET, fit } from './lib/budget'
import { config } from './config'

/** Русская форма по числу: 1 минута, 2 минуты, 5 минут. */
const plural = (n: number, one: string, few: string, many: string): string => {
  const m100 = n % 100
  const m10 = n % 10
  if (m100 >= 11 && m100 <= 14) return many
  if (m10 === 1) return one
  return m10 >= 2 && m10 <= 4 ? few : many
}

/** Имя в строке `who` (отправитель и получатель + метки укладываются в BUDGET.line). */
const WHO_NAME = 14

/** Получатель уже назван в `from` («Dev chat (group)» → чат «Dev chat»): «To:» не повторяем. */
const sameChat = (from: string, to: string | null): boolean =>
  to === null || to === from || to === from.replace(/ \([^)]*\)$/, '')

/** Строка `meta` карточки: имя сжимается так, чтобы вся строка влезла в BUDGET.line. */
const metaLine = (pos: number, total: number, prefix: string, who: string, age: string): string => {
  const head = `${pos}/${total} · ${prefix}`
  const tail = ` · ${age}`
  return head + fit(who, Math.min(BUDGET.from, BUDGET.line - head.length - tail.length)) + tail
}

/**
 * Все строки очков, два словаря одной формы. Правила текста — docs/product/glasses-ux-v2.md §2:
 * фразами, без сокращений, подсказок не больше двух. Бюджеты — lib/budget.ts.
 * Знаки ✓ ✕ ʻ в шрифте очков не рисуются. Русский — основной, английский — перевод.
 */
const en = {
  common: {
    /** Сообщение из одних эмодзи: в шрифте очков их нет. */
    emojiOnly: '(emoji)',
  },
  idle: {
    /** Шапка главного (S1, glasses-ux-v2): имя продукта только здесь. */
    header: (paused: boolean, waiting: number): string =>
      paused
        ? 'Helmi · paused'
        : waiting > 0
          ? `Helmi · waiting for you: ${waiting}`
          : 'Helmi · all calm',
    /** Часы главного экрана: местное время устройства, 24 ч. */
    clock: (d: Date): string =>
      `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`,
    waiting: (n: number): string => `${n} waiting`,
    /** Тихая строка, пока серия сообщений не закрылась: один собеседник — имя, иначе число. */
    incoming: (n: number, from?: string): string =>
      n <= 0 ? '' : n === 1 && from ? `${fit(from, BUDGET.from)} is writing…` : `${n} incoming`,
    tapToReview: '▶ Tap — review',
    holdToCommand: 'Hold — tell the agent',
    footer: (doneToday: number, tgOk: boolean, calOk: boolean): string =>
      `Done: ${doneToday} · Telegram ${tgOk ? '●' : '○'} · Calendar ${calOk ? '●' : '○'}`,
    /** Вместо тихой строки серии, пока движок агента не подключён (integrations.ai = down). */
    aiDown: 'AI not connected',
  },
  card: {
    meta: (pos: number, total: number, from: string, age: string): string =>
      metaLine(pos, total, '', from, age),
    /** Получатель вместо отправителя в `meta`: карточка с tg.send_* (глагол «To»). */
    metaTo: (pos: number, total: number, chat: string, age: string): string =>
      metaLine(pos, total, 'To: ', chat, age),
    /** Пометка в начале `gist`: у карточки есть фото, а ИИ его не видел (до «Show photo to AI»). */
    photo: '[photo] ',
    proposal: (text: string): string => `▶ ${fit(text, BUDGET.proposal)}`,
    title: 'Inbox',
    /** Шапка S2: заголовок и возраст карточки. */
    header: (age: string): string => `Inbox · ${age}`,
    pos: (pos: number, total: number): string => `${pos} of ${total}`,
    /** Строка `who`: отправитель, получатель (если это не он) и пометка фото. */
    who: (from: string, to: string | null, photo: boolean, voice: boolean): string =>
      [
        fit(from, sameChat(from, to) ? BUDGET.from : WHO_NAME),
        to !== null && !sameChat(from, to) ? `To: ${fit(to, WHO_NAME)}` : '',
      ]
        .filter(Boolean)
        .concat(voice ? ['voice'] : [])
        .concat(photo ? ['photo'] : [])
        .join(' · '),
    /** Последняя видимая строка длинного входящего. */
    moreLines: (n: number): string => `… ${n} more ${n === 1 ? 'line' : 'lines'}`,
    hint: 'Tap — send · Swipe — next',
    /** Подсказки длинного ответа и карточки без отправки (календарь). */
    hintMore: (page: number, total: number): string => `Swipe — read on · ${page}/${total}`,
    hintDo: 'Tap — do · Swipe — next',
    /** Карточка уже не ждёт тапа (approved/executing/expired): подсказка вместо `hint`. */
    held: {
      approved: 'Approved · Double tap — close',
      executing: 'Sending… · Double tap — close',
      expired: 'Expired · Double tap — close',
    },
    age: {
      now: 'just now',
      unknown: 'time unknown',
      min: (n: number): string => `${n} ${n === 1 ? 'minute' : 'minutes'} ago`,
      hour: (n: number): string => `${n} ${n === 1 ? 'hour' : 'hours'} ago`,
      day: (n: number): string => `${n} ${n === 1 ? 'day' : 'days'} ago`,
    },
    /** Составная карточка (2+ действий одному человеку): `proposal` и строки `preview`. */
    kind: {
      'tg.send_message': 'reply',
      'tg.send_link': 'link',
      'cal.create_event': 'event',
      'reminder.create': 'reminder',
    },
    composite: (kinds: string[]): string => `${kinds.length} actions: ${kinds.join(', ')}`,
    actionLine: (kind: string, body: string): string => `${kind}: ${body}`,
  },
  listening: {
    title: '● Listening…',
    release: 'Release — send',
    tapToSend: 'Tap — send',
    level: ['▁', '▂', '▃', '▅', '▆'],
  },
  thinking: {
    title: 'Thinking…',
    step: (text: string): string => fit(text, BUDGET.step),
    still: 'Still thinking…',
  },
  done: {
    title: 'Done',
    sentTo: (name: string): string => `Sent to ${fit(name, BUDGET.from)}`,
    event: (when: string): string => `Event: ${fit(when, BUDGET.from)}`,
  },
  /** Окно отмены после тапа: сервер держит карточку NOD_UNDO_SECONDS до исполнителя. */
  sending: {
    to: (chat: string): string => `To: ${fit(chat, BUDGET.from)}`,
    /** Ответ длинный и листается: страница рядом с адресатом, отсчёт остаётся в `hint`. */
    toPage: (chat: string, page: number, total: number): string =>
      `To: ${fit(chat, BUDGET.from)} · ${page}/${total}`,
    countdown: (n: number): string => `Sending in ${n}… Tap — undo`,
    /** Окно кончилось (или счёт ещё не пришёл): отменять уже нельзя. */
    now: 'Sending…',
    /** undo отправлен, ждём ответ сервера. */
    undoing: 'Undoing…',
  },
  failed: {
    title: 'Failed',
    undoFailed: 'Could not undo, still sending',
    unknown: 'Something went wrong',
    photoUnavailable: 'Photo unavailable',
    splitUnavailable: 'Could not split',
    /** `stale_card`: карточку успели изменить, пока шло действие из меню. */
    stale: 'The card changed',
    timeout: 'Took too long',
    notSent: 'Not sent',
    micUnavailable: 'Microphone unavailable',
    /** Причина от бэкенда ≤ 40 (контракт card.failed.error). */
    reason: (text: string): string => fit(text, BUDGET.proposal),
  },
  offline: {
    title: '○ No connection to Helmi',
    retrying: 'Reconnecting…',
  },
  pairing: {
    title: 'Pair Helmi',
    open: (url: string): string => `Open ${fit(url, BUDGET.url)} on your laptop`,
    code: (code: string): string => `Code: ${fit(code, BUDGET.code)}`,
    waiting: 'Waiting for the code…',
  },
  /** Универсальный экран агента (S6 список дел, S7 дело): glasses-ux-v2 §3. «Helmi» внутри агента не пишется. */
  agent: {
    /** Имя агента в шапке; чужие id (кастомные агенты) — `generic`. */
    names: {
      inbox: 'Inbox',
      errands: 'Errands',
      clients: 'Clients',
      pitcher: 'Pitcher',
      generic: 'Agent',
    },
    /** Знак состояния дела: ★ нужен ты, ◐ в работе или ждём, ■ сделано. */
    glyph: { needs_you: '★', failed: '★', working: '◐', waiting: '◐', done: '■' },
    /** Первая строка дела: курсор ▶ у выбранного, у остальных отступ той же ширины. */
    row: (selected: boolean, glyph: string, title: string): string =>
      `${selected ? '▶ ' : '   '}${glyph} ${fit(title, BUDGET.line - 5)}`,
    /** Вторая строка дела: одна фраза агента под знаком состояния. */
    rowLine: (line: string): string => `   ${fit(line, BUDGET.line - 3)}`,
    empty: 'All done. Nothing new.',
    /** Шапка S7: агент и, если есть, с кем дело; влезает в BUDGET.header. */
    itemHeader: (agent: string, who?: string): string =>
      fit(who ? `${agent} · ${who}` : agent, BUDGET.header),
    /** Действие дела, которое ждёт тапа. */
    act: (ask: string): string => `▶ ${fit(ask, BUDGET.gist)}`,
    /** «Сейчас» у сделанного дела. */
    nowDone: (text: string): string => `■ ${fit(text, BUDGET.preview)}`,
    /** Действие сделанного дела: чек «что ушло» (S8, CP2). */
    receipt: 'Tap — show what was sent',
    hint: {
      list: 'Tap — open · Swipe — next',
      act: 'Tap — yes · Double tap — back',
      back: 'Double tap — back',
      /** Тап по действию в моках: ничего не отправляется. */
      demo: 'Demo: nothing was sent',
    },
  },
  menu: {
    command: 'Command',
    pause: 'Pause agent',
    resume: 'Resume agent',
    clear: 'Clear queue',
    refresh: 'Refresh',
    /** Только на CARD, если у карточки есть фото; анализ фото — лишь по этому действию. */
    look: 'Show photo to AI',
    /** Только на CARD, если карточка собрана из ≥ 2 сообщений: каждое сообщение — отдельная карточка. */
    split: 'Split messages',
  },
}

type Copy = typeof en

const ru: Copy = {
  common: {
    emojiOnly: '(эмодзи)',
  },
  idle: {
    header: (paused, waiting) =>
      paused
        ? 'Helmi · пауза'
        : waiting > 0
          ? `Helmi · тебя ждут: ${waiting}`
          : 'Helmi · всё спокойно',
    clock: en.idle.clock,
    waiting: (n) => `Ждут тебя: ${n}`,
    incoming: (n, from) =>
      n <= 0 ? '' : n === 1 && from ? `${fit(from, BUDGET.from)} пишет…` : `Входящих: ${n}`,
    tapToReview: '▶ Тап — разобрать',
    holdToCommand: 'Удерживай — сказать агенту',
    footer: (doneToday, tgOk, calOk) =>
      `Сделано: ${doneToday} · Telegram ${tgOk ? '●' : '○'} · Календарь ${calOk ? '●' : '○'}`,
    aiDown: 'ИИ не подключён',
  },
  card: {
    meta: (pos, total, from, age) => metaLine(pos, total, '', from, age),
    metaTo: (pos, total, chat, age) => metaLine(pos, total, 'Кому: ', chat, age),
    photo: '[фото] ',
    proposal: en.card.proposal,
    title: 'Входящие',
    header: (age) => `Входящие · ${age}`,
    pos: (pos, total) => `${pos} из ${total}`,
    who: (from, to, photo, voice) =>
      [
        fit(from, sameChat(from, to) ? BUDGET.from : WHO_NAME),
        to !== null && !sameChat(from, to) ? `Кому: ${fit(to, WHO_NAME)}` : '',
      ]
        .filter(Boolean)
        .concat(voice ? ['голосовое'] : [])
        .concat(photo ? ['фото'] : [])
        .join(' · '),
    moreLines: (n) => `… ещё ${n} ${plural(n, 'строка', 'строки', 'строк')}`,
    hint: 'Тап — отправить · Свайп — дальше',
    hintMore: (page, total) => `Свайп — дочитать · ${page}/${total}`,
    hintDo: 'Тап — сделать · Свайп — дальше',
    held: {
      approved: 'Принято · Двойной тап — закрыть',
      executing: 'Отправляю… · Двойной тап — закрыть',
      expired: 'Устарело · Двойной тап — закрыть',
    },
    age: {
      now: 'только что',
      unknown: 'время неизвестно',
      min: (n) => `${n} ${plural(n, 'минуту', 'минуты', 'минут')} назад`,
      hour: (n) => `${n} ${plural(n, 'час', 'часа', 'часов')} назад`,
      day: (n) => `${n} ${plural(n, 'день', 'дня', 'дней')} назад`,
    },
    kind: {
      'tg.send_message': 'ответ',
      'tg.send_link': 'ссылка',
      'cal.create_event': 'встреча',
      'reminder.create': 'напоминание',
    },
    composite: (kinds) =>
      `${kinds.length} ${plural(kinds.length, 'действие', 'действия', 'действий')}: ${kinds.join(', ')}`,
    actionLine: en.card.actionLine,
  },
  listening: {
    title: '● Слушаю…',
    release: 'Отпусти — отправить',
    tapToSend: 'Тап — отправить',
    level: en.listening.level,
  },
  thinking: {
    title: 'Думаю…',
    step: en.thinking.step,
    still: 'Всё ещё думаю…',
  },
  done: {
    title: 'Готово',
    sentTo: (name) => `Отправлено: ${fit(name, BUDGET.from)}`,
    event: (when) => `Встреча: ${fit(when, BUDGET.from)}`,
  },
  sending: {
    to: (chat) => `Кому: ${fit(chat, BUDGET.from)}`,
    toPage: (chat, page, total) => `Кому: ${fit(chat, BUDGET.from)} · ${page}/${total}`,
    countdown: (n) => `Отправлю через ${n}… Тап — отменить`,
    now: 'Отправляю…',
    undoing: 'Отменяю…',
  },
  failed: {
    title: 'Ошибка',
    undoFailed: 'Не удалось отменить, отправляю',
    unknown: 'Что-то пошло не так',
    photoUnavailable: 'Фото недоступно',
    splitUnavailable: 'Не удалось разделить',
    stale: 'Карточка изменилась',
    timeout: 'Слишком долго',
    notSent: 'Не отправлено',
    micUnavailable: 'Микрофон недоступен',
    reason: en.failed.reason,
  },
  offline: {
    title: '○ Нет связи с Helmi',
    retrying: 'Переподключаюсь…',
  },
  pairing: {
    title: 'Подключение Helmi',
    open: (url) => `Открой ${fit(url, BUDGET.url)} на ноутбуке`,
    code: en.pairing.code,
    waiting: 'Жду код…',
  },
  agent: {
    names: {
      inbox: 'Входящие',
      errands: 'Поручения',
      clients: 'Клиенты',
      pitcher: 'Питчер',
      generic: 'Агент',
    },
    glyph: en.agent.glyph,
    row: en.agent.row,
    rowLine: en.agent.rowLine,
    empty: 'Всё сделано. Новых дел нет.',
    itemHeader: en.agent.itemHeader,
    act: en.agent.act,
    nowDone: en.agent.nowDone,
    receipt: 'Тап — показать, что ушло',
    hint: {
      list: 'Тап — открыть · Свайп — дальше',
      act: 'Тап — да · Двойной тап — назад',
      back: 'Двойной тап — назад',
      demo: 'Демо: ничего не отправлено',
    },
  },
  menu: {
    command: 'Команда',
    pause: 'Пауза агента',
    resume: 'Снять паузу',
    clear: 'Очистить очередь',
    refresh: 'Обновить',
    look: 'Показать фото ИИ',
    split: 'Разделить',
  },
}

export const dictionaries: Record<'en' | 'ru', Copy> = { en, ru }

export const copy: Copy = dictionaries[config.lang]
