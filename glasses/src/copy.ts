import { BUDGET, fit } from './lib/budget'

const toLine = (chat: string): string => `To: ${fit(chat, BUDGET.from)}`

/** Все строки очков. Бюджеты длины — docs/product/glasses-ux.md. Знаки ✓ ✕ ʻ в шрифте очков не рисуются. */
export const copy = {
  common: {
    /** Сообщение из одних эмодзи: в шрифте очков их нет. */
    emojiOnly: '(emoji)',
  },
  idle: {
    header: (paused: boolean) => (paused ? 'NOD  ○ paused' : 'NOD  ● live'),
    /** Часы главного экрана: местное время устройства, 24 ч. */
    clock: (d: Date) =>
      `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`,
    waiting: (n: number) => `${n} waiting`,
    /** Тихая строка, пока серия сообщений не закрылась: один собеседник — имя, иначе число. */
    incoming: (n: number, from?: string) =>
      n <= 0 ? '' : n === 1 && from ? `${fit(from, BUDGET.from)} is writing…` : `${n} incoming`,
    tapToReview: '▶ Tap to review',
    holdToCommand: 'Hold to give a command',
    footer: (doneToday: number, tgOk: boolean, calOk: boolean) =>
      `${doneToday} done today · TG ${tgOk ? '●' : '○'} · CAL ${calOk ? '●' : '○'}`,
  },
  card: {
    meta: (pos: number, total: number, from: string, age: string) =>
      `${pos}/${total} · ${fit(from, BUDGET.from)} · ${age}`,
    /** Получатель вместо отправителя в `meta`: карточка с tg.send_* (глагол «To»). */
    metaTo: (pos: number, total: number, chat: string, age: string) =>
      `${pos}/${total} · ${toLine(chat)} · ${age}`,
    /** Пометка в начале `gist`: у карточки есть фото, а ИИ его не видел (до «Show photo to AI»). */
    photo: '[photo] ',
    proposal: (text: string) => `▶ ${fit(text, BUDGET.proposal)}`,
    hint: 'tap: do it · 2×: skip · swipe: next',
    /** Карточка уже не ждёт тапа (approved/executing/expired): подсказка вместо `hint`. */
    held: {
      approved: 'approved · 2×: close',
      executing: 'sending… · 2×: close',
      expired: 'expired · 2×: close',
    },
    age: {
      now: 'now',
      unknown: '?',
      min: (n: number) => `${n}m`,
      hour: (n: number) => `${n}h`,
      day: (n: number) => `${n}d`,
    },
    /** Составная карточка (2+ действий одному человеку): `proposal` и строки `preview`. */
    kind: {
      'tg.send_message': 'reply',
      'tg.send_link': 'link',
      'cal.create_event': 'event',
      'reminder.create': 'reminder',
    },
    composite: (kinds: string[]) => `${kinds.length} actions: ${kinds.join(', ')}`,
    actionLine: (kind: string, body: string) => `${kind}: ${body}`,
  },
  listening: {
    title: '● Listening…',
    release: 'release to send',
    tapToSend: 'tap to send',
    level: ['▁', '▂', '▃', '▅', '▆'],
  },
  thinking: {
    title: 'Thinking…',
    step: (text: string) => fit(text, BUDGET.step),
    still: 'Still working…',
  },
  done: {
    title: 'Done',
    sentTo: (name: string) => `Sent to ${fit(name, BUDGET.from)}`,
    event: (when: string) => `Event: ${fit(when, BUDGET.from)}`,
  },
  /** Окно отмены после тапа: сервер держит карточку NOD_UNDO_SECONDS до исполнителя. */
  sending: {
    to: toLine,
    countdown: (n: number) => `Sending in ${n}… tap to undo`,
    /** Окно кончилось (или счёт ещё не пришёл): отменять уже нельзя. */
    now: 'Sending…',
    /** undo отправлен, ждём ответ сервера. */
    undoing: 'Undoing…',
  },
  failed: {
    title: 'Failed',
    undoFailed: 'Undo failed, still sending',
    unknown: 'Something went wrong',
    photoUnavailable: 'Photo unavailable',
    splitUnavailable: 'Split unavailable',
    /** `stale_card`: карточку успели изменить, пока шло действие из меню. */
    stale: 'Card changed',
    timeout: 'Took too long',
    notSent: 'Not sent',
    micUnavailable: 'Mic unavailable',
    /** Причина от бэкенда ≤ 40 (контракт card.failed.error). */
    reason: (text: string) => fit(text, BUDGET.proposal),
  },
  offline: {
    title: "Can't reach Nod",
    retrying: 'retrying…',
  },
  pairing: {
    title: 'Pair Nod',
    open: (url: string) => `Open ${fit(url, BUDGET.url)} on your laptop`,
    code: (code: string) => `Code: ${fit(code, BUDGET.code)}`,
    waiting: 'Waiting for code…',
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
    split: 'Split',
  },
} as const
