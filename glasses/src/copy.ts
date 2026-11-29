import { BUDGET, blankLike, fit, fitPx, graphemes, textPx } from './lib/budget'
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
/** Курсор строки списка: ▶ у выбранной, у остальных пробелы той же ширины (текст всех строк на одном x). */
const MARK = '▶ '
const mark = (selected: boolean): string => (selected ? MARK : blankLike(MARK))
/** Слот знака дела ★: у строк без знака тот же отступ. Текст и деталь дела стоят после `mark + slot`. */
const STAR = '★ '
const rowIndent = (): string => blankLike(MARK + STAR)

/** Получатель уже назван в `from` («Dev chat (group)» → чат «Dev chat»): «To:» не повторяем. */
/** Имя для сравнения: без «(…)», эмодзи и знаков, без регистра. */
const nameKey = (s: string): string =>
  s
    .replace(/ \([^)]*\)$/, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N} ]/gu, '')
    .replace(/\s+/g, ' ')
    .trim()

/** Получатель — тот же человек, что прислал (личный чат): имя в Telegram и имя контакта могут отличаться регистром и эмодзи. */
const sameChat = (from: string, to: string | null): boolean => {
  if (to === null || to === from) return true
  const a = nameKey(from)
  const b = nameKey(to)
  return a !== '' && a === b // равенство, не префикс: группа «Alina team» — не личка Alina
}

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
/** F33: названия языков переписки по коду; «другого языка» — для остальных. */
const LANG_EN = { ru: 'Russian', en: 'English', uz: 'Uzbek' }
const LANG_RU = { ru: 'русского', en: 'английского', uz: 'узбекского' }

const en = {
  common: {
    /** Сообщение из одних эмодзи: в шрифте очков их нет. */
    emojiOnly: '(emoji)',
  },
  idle: {
    /** Шапка главного (S1, glasses-ux-v2): имя продукта только здесь. */
    header: (paused: boolean): string => (paused ? 'Helmi · paused' : 'Helmi'),
    /** Часы главного экрана: местное время устройства, 24 ч. */
    clock: (d: Date): string =>
      `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`,
    waiting: (n: number): string => `${n} waiting`,
    /** Тихая строка, пока серия сообщений не закрылась: один собеседник — имя; серия уже читается (имени нет) или их несколько — «Читаю сообщения». */
    incoming: (n: number, from?: string): string =>
      n <= 0
        ? ''
        : n === 1 && from
          ? `${fit(from, BUDGET.from)} is writing…`
          : n === 1
            ? 'Reading messages…'
            : `Reading messages: ${n}`,
    tapToReview: '▶ Tap — review',
    holdToCommand: 'Hold — tell the agent',
    footer: (doneToday: number, tgOk: boolean, calOk: boolean): string =>
      `Done: ${doneToday} · Telegram ${tgOk ? '●' : '○'} · Calendar ${calOk ? '●' : '○'}`,
    /** Вместо тихой строки серии, пока движок агента не подключён (integrations.ai = down). */
    aiDown: 'AI not connected',
    /** Ожидающий пользователь (live): Telegram ещё не подключён, вход — на телефоне. */
    tgDown: 'Sign in to Telegram on your phone',
    /** Строка плитки S1: курсор ▶ у выбранной, имя и фраза статуса; всё в BUDGET.line. */
    tile: (selected: boolean, name: string, line: string, px: number): string => {
      const head = `${mark(selected)}${fit(name, 20)} · `
      return head + fitPx(line, px - textPx(head))
    },
    /** Строка «Ещё N» на S1: открывает список остальных агентов. */
    more: (n: number): string => `${n} more`,
    /** Курсор выбранной колонки S1' (стоит левее имени). */
    cursor: '▶ ',
    moreTitle: 'More agents',
    /** S1' (glasses-ux-v3): подпись колонки — курсор ▶, имя агента целиком (переносится на 2 строки по ширине, не по знакам), статус. */
    name: (name: string): string => fit(name, 40),
    /** Статус плитки: переносится по ширине колонки (layout.ts), режет по слову только то, что не влезло в 3 строки. */
    status: (line: string): string => fit(line, 120),
    /** Статус выбранной колонки целиком: он бежит строкой, если не влезает. */
    statusFull: (line: string): string => fit(line, 120),
    hidden: (n: number): string => `${n} hidden`,
    /** 4-я колонка S1': текстом, не картинкой. */
    newAgent: '+',
    newAgentLabel: 'New agent',
    /** Одна строка в 4-й колонке S1': плюс и подпись. */
    newAgentRow: '+ New agent',
    /** Подсказки S1: главное действие слева, второе справа (не больше двух). */
    hint: 'Tap — open · Hold — speak',
    moreHint: 'Tap — open · Double tap — back',
  },
  /** Имена персонажей (glossary.md «Персонажи»): подпись под картинкой и шапка карточки. */
  characters: {
    postman: 'Postman',
    negotiator: 'Negotiator',
    seller: 'Seller',
    owl: 'Digest Owl',
    scout: 'Scout',
    rookie: 'Rookie',
    secretary: 'Secretary',
    archivist: 'Archivist',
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
    /** Строка `who`: отправитель, получатель (если это не он) и пометка фото. `noFrom` — имя уже стоит в сути. */
    who: (
      from: string,
      to: string | null,
      photo: boolean,
      voice: boolean,
      noFrom: boolean = false,
    ): string =>
      [
        noFrom ? '' : fit(from, sameChat(from, to) ? BUDGET.from : WHO_NAME),
        to !== null && !sameChat(from, to) ? `To: ${fit(to, WHO_NAME)}` : '',
      ]
        .filter(Boolean)
        .concat(voice ? ['voice'] : [])
        .concat(photo ? ['photo'] : [])
        .join(' · '),
    /** F33: подписи переводов под оригиналом (перевод в очки приходит с бэкенда). */
    translated: {
      from: (lang: string): string =>
        `Translated from ${(LANG_EN as Record<string, string>)[lang] ?? 'another language'}:`,
      forYou: 'Translation for you:',
      /** S2' (v3): тусклая сноска под входящим (в нём уже перевод) и перевод черновика под ответом. */
      note: (lang: string): string =>
        `translated from ${(LANG_EN as Record<string, string>)[lang] ?? 'another language'}`,
      draft: (text: string): string => `= ${text}`,
    },
    /** Последняя видимая строка длинного входящего. */
    moreLines: (n: number): string => `… ${n} more ${n === 1 ? 'line' : 'lines'}`,
    hint: 'Tap — send · Swipe — next',
    /** Последняя карточка очереди: свайпать некуда. */
    hintLast: 'Tap — send',
    /** S2' (v3): шапка «ПЕРСОНАЖ · агент · время» и позиция в очереди («1/3», у единственной карточки пусто). */
    heroHeader: (hero: string, agent: string, age: string, pos: string): string =>
      [hero, agent, age, pos].filter(Boolean).join(' · '),
    posShort: (pos: number, total: number): string => (total > 1 ? `${pos}/${total}` : ''),
    /** Черновик ответа акцентом; календарь и составные карточки показывают текст как есть. */
    reply: (text: string): string => `I'd reply: «${text}»`,
    /** S2' на v4-сетке: «Отвечу:» отдельной тусклой строкой над черновиком в кавычках. */
    replyLead: "I'd reply:",
    replyQuote: (text: string): string => `«${text}»`,
    /** S2' (v3): меню действий. Выбранный пункт в рамке отмечен ▶, остальные тусклые. */
    act: {
      send: 'Send',
      do: 'Do it',
      edit: 'Say it differently',
      later: 'Later',
      whole: 'Show whole',
      back: 'Back',
    },
    pick: (label: string): string => `▶ ${label}`,
    /** Зазор между тусклыми пунктами меню. */
    gap: '   ',
    /** Зазор между пунктами меню S2', если все они помещаются в строку (эталон card.png). */
    gapWide: '      ',
    /** Показать целиком: листание полного текста, тап на последней странице отправляет. */
    hintFull: 'Tap — send · Double tap — back',
    hintDoLast: 'Tap — do',
    /** Подсказки длинного ответа и карточки без отправки (календарь). */
    hintMore: (page: number, total: number): string => `Swipe — read on · ${page}/${total}`,
    hintDo: 'Tap — do · Swipe — next',
    /** Карточка дела, открытая с экрана дела: одна, листается свайпом до конца. */
    hintErrand: 'Tap — yes · Double tap — back',
    /** S15: «Пока «Входящие» были на паузе…» — текст фразы приходит с бэкенда, остальное здесь. */
    catchUp: { act: '▶ Go through them?', hint: 'Tap — yes · Double tap — skip' },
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
      'tg.send_message': 'message',
      'tg.send_link': 'link',
      'cal.create_event': 'meeting',
      'gmail.send': 'email',
      'reminder.create': 'reminder',
    },
    composite: (kinds: string[]): string => `${kinds.length} actions: ${kinds.join(', ')}`,
    actionLine: (kind: string, body: string): string =>
      `${kind.charAt(0).toUpperCase()}${kind.slice(1)}: ${body}`,
  },
  listening: {
    title: '● Listening…',
    release: 'Release — send',
    tapToSend: 'Tap — send',
    /** S11' (glasses-ux-v3): тап на «+ Новый агент». */
    newAgent: 'Say which agent you need',
    level: ['▁', '▂', '▃', '▅', '▆'],
  },
  thinking: {
    title: 'Thinking…',
    step: (text: string): string => fit(text, BUDGET.step),
    still: 'Still thinking…',
    /** S9 агента: что делает агент (дело). */
    working: (what: string): string => `● Working on: ${fit(what, BUDGET.gist)}`,
  },
  done: {
    title: 'Done',
    /** Подсказка внизу S3: тап ничего не делает, на главный ведёт двойной тап (или таймер). */
    hint: 'Double tap — home',
    sentTo: (name: string): string => `Sent to ${fit(name, BUDGET.from)}`,
    event: (when: string): string => `Event: ${fit(when, BUDGET.from)}`,
    /** День недели и время встречи для `event`. */
    when: (day: string, time: string): string => `${day} ${time}`,
  },
  /** Окно отмены после тапа: сервер держит карточку NOD_UNDO_SECONDS до исполнителя. */
  sending: {
    to: (chat: string): string => `■ Sent: ${fit(chat, BUDGET.from)}`,
    /** Ответ длинный и листается: страница рядом с адресатом, отсчёт остаётся в `hint`. */
    toPage: (chat: string, page: number, total: number): string =>
      `■ Sent: ${fit(chat, BUDGET.from)} · ${page}/${total}`,
    /** Заголовок окна, пока идёт отмена: «Отмена» вместо «Sent», та же страница ответа. */
    cancelling: (chat: string, page = 0, total = 0): string =>
      `■ Cancelling: ${fit(chat, BUDGET.from)}${total > 1 ? ` · ${page}/${total}` : ''}`,
    /** Цифра — секунды до отправки, обновляется textContainerUpgrade (F4-1). */
    countdown: (n: number): string => `Tap — undo · ${n}`,
    /** Последняя секунда окна: отменять уже нельзя (запас на сеть), счёт доходит до 1. */
    late: (n: number): string => `Sending… ${n}`,
    /** Окно кончилось (или счёт ещё не пришёл): отменять уже нельзя. */
    now: 'Sending…',
    /** Тост после отмены (1,5 с, F4-2). */
    undone: 'Undone, nothing was sent',
    /** undo отправлен, ждём ответ сервера. */
    undoing: 'Undoing…',
  },
  failed: {
    title: 'Failed',
    undoFailed: 'Could not undo, still sending',
    unknown: 'Failed, try again',
    /** Причины `card.failed.error` по узнанной фразе бэкенда (`FAIL_SIGNS`); неизвестная → `unknown`. */
    reasons: {
      tgUnavailable: 'Telegram is not responding',
      tgOff: 'Telegram is not linked',
      googleOff: 'Google is not linked',
      chatNotAllowed: 'No access to this chat',
      calFailed: 'Calendar is not responding',
      notSupported: 'Cannot do this yet',
      sendFailed: 'Could not send, try again',
      sendUnsure: 'Not sure it went out, check Telegram',
      sentPart: 'Only part was sent',
      aiOff: 'AI is not connected',
      paused: 'Agent is paused',
      aiDown: 'AI is not responding',
      timeout: 'Took too long',
    },
    /** `no_speech`: удержание без речи (тишина или STT выдумал текст). */
    noSpeech: "Didn't catch that, hold and speak",
    photoUnavailable: 'Photo unavailable',
    splitUnavailable: 'Could not split',
    /** `stale_card`: карточку успели изменить, пока шло действие из меню. */
    stale: 'The card changed',
    /** `unknown_draft` на создании агента (S11). */
    draftGone: 'Draft expired, say it again',
    timeout: 'Took too long',
    notSent: 'Not sent',
    /** Команда не ушла: нет связи с бэкендом (вместо ожидания до тайм-аута). */
    offline: 'No connection',
    /** Ошибку можно повторить (`card.failed.retry`): действие и подсказка под причиной. */
    retry: '▶ Retry?',
    retryHint: 'Tap — retry · Double tap — close',
    micUnavailable: 'Microphone unavailable',
    /** `error` бэкенда на голос агента: пауза или нет ключа ИИ. */
    paused: 'Agent is paused',
    aiOff: 'AI is not connected',
    /** Причина от бэкенда ≤ 40 (контракт card.failed.error). */
    reason: (text: string): string => fit(text, BUDGET.error),
  },
  offline: {
    title: '○ No connection',
    retrying: 'Reconnecting…',
    /** Двойной тап на офлайне закрывает плагин (machine: shutdown). */
    hint: 'Double tap — close',
  },
  /** S20 (glasses-ux-v3): до сопряжения — только просьба и код цифрами с пробелами (INV-10d: больше ничего). */
  pairing: {
    ask: 'Open Helmi on your phone and enter the code',
    code: (code: string): string => graphemes(fit(code, BUDGET.code)).join(' '),
    waiting: 'Waiting for the code…',
  },
  /** Тост после пункта меню «Не читать чат»: чат больше не читается, карточка ушла. */
  stopped: 'No longer reading this chat',
  /** Разделитель между шапкой и телом (один знак, повторяется на ширину). */
  rule: '━',
  /** Текстовые знаки на месте глифов-картинок, пока PNG нет (набор знаков, которые рисует шрифт очков). */
  glyph: { waiting: '●', handoff: '▶', check: '■', clock: '○', lock: '□' },
  /** S21 (glasses-ux-v3): дневной лимит, `status.agent = 'resting'`. */
  resting: {
    now: 'Helmi is resting until tomorrow',
    limit: 'Daily limit reached',
    bot: 'Important things will come to the bot',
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
    /** Знак дела: только ★ «нужен ты»; остальные без знака — выбор отмечает один ▶, яркость у строк одинаковая. */
    glyph: { needs_you: '★', failed: '★', working: '', waiting: '', done: '' },
    /** Первая строка дела: курсор ▶ у выбранного, у остальных отступ той же ширины. */
    row: (selected: boolean, glyph: string, title: string, px: number): string => {
      const head = mark(selected) + (glyph ? glyph + ' ' : blankLike(STAR))
      return head + fitPx(title, px - textPx(head))
    },
    /** Вторая строка дела: одна фраза агента, на том же x, что и название. */
    rowLine: (line: string, px: number): string =>
      rowIndent() + fitPx(line, px - textPx(rowIndent())),
    empty: 'All done. Nothing new.',
    /** S6' пустые Входящие: число крупно, справа подпись и мелкая строка под ней (refs/v4/inbox_empty.png). */
    hiddenCaption: 'hidden today',
    hiddenSub: "don't need you",
    /** Пусто во Входящих, второй строкой: сколько сообщений триаж скрыл сегодня (F2-11). */
    hiddenToday: (n: number): string =>
      `Today I hid ${n} ${n === 1 ? 'message' : 'messages'} that ${n === 1 ? "doesn't" : "don't"} need you.`,
    /** Шапка S7: агент и, если есть, с кем дело; влезает в BUDGET.header. */
    itemHeader: (agent: string, who?: string): string =>
      fit(who ? `${agent} · ${who}` : agent, BUDGET.header),
    /** F23: строка цепочки дела над «сейчас»: «Входящие · Поручения · Календарь», перед ней картинка-стрелка handoff; step — сколько агентов уже участвовало. */
    chain: (from: string, to: string, step: number): string =>
      fit(
        [
          from,
          to,
          ...(step >= 3 ? [en.handoff.calendar] : []),
          ...(step >= 4 ? [en.handoff.promises] : []),
        ].join(' · '),
        BUDGET.line,
      ),
    /** Пункт меню дела: короткая подпись `act` от агента («Предложить 16:30»); без неё — did.act, а вопрос `ask` идёт в тело. */
    act: (ask: string): string => ask,
    /** Пункты меню дела без подписи агента: чек у сделанного, заметка, общий глагол. */
    did: { receipt: 'Show what was sent', note: 'Got it', act: 'Do it' },
    /** «Сейчас» у сделанного дела. */
    nowDone: (text: string): string => `■ ${fit(text, BUDGET.preview)}`,
    /** Действие сделанного дела: чек «что ушло» (S8, CP2). */
    receipt: 'Tap — show what was sent',
    hint: {
      list: 'Tap — open · Hold — tell the agent',
      act: 'Tap — yes · Hold — say it differently',
      back: 'Double tap — back',
      /** Заметка агента без карточки и вопроса: тап закрывает. */
      note: 'Tap — got it',
      /** Тап по действию, для которого на сервере нет карточки или действия. */
      unavailable: 'Not available yet',
    },
    /** S14: суфлёр. Счётчик кусков и подсказка (на последнем куске «дальше» нет). */
    prompter: {
      pos: (n: number, total: number): string => `${n} of ${total}`,
      head: (label: string, n: number, total: number): string => `${label} · ${n} of ${total}`,
      hint: (last: boolean): string =>
        last ? 'Double tap — back · Hold — rehearse aloud' : 'Swipe — next · Hold — rehearse aloud',
    },
  },
  /** S11 «Новый агент · Понял так» и S12 «Запомнил» (glasses-ux-v2 §3). */
  newAgent: {
    /** Шапка: имя режется так, чтобы вся строка влезла в BUDGET.header, закрывающая кавычка на месте. */
    header: (name: string): string => `New agent · “${fit(name, BUDGET.header - 16)}”`,
    /** Пометка у додуманной строки: пусто — голый «~» в конце читался как мусор (баг 29.11). */
    /** Эксперимент S11 из картинок: заголовок «Понял так». */
    gotIt: 'Got it',
    assumed: '',
    /** S11'-img (кадр картинкой): знак пункта и подпись справа от цифры пробного прогона (`scanned` — сколько сообщений просмотрено). */
    bullet: '•',
    trialOf: (scanned?: number): string =>
      `of last ${scanned === undefined ? 'messages' : scanned} — would act`,
    /** Пробный прогон по последним сообщениям одной фразой (цифра и подпись; не «вчера»). */
    trial: (n: number, scanned?: number): string => `${n} ${en.newAgent.trialOf(scanned)}`,
    createdHint: 'Set it up in detail on the phone',
    /** S11': вопросы анкеты — варианты списком, затем «пропустить» и «хватит, делай». */
    pick: (selected: boolean, label: string): string => `${selected ? '▶ ' : '   '}${label}`,
    skip: 'Skip',
    enough: 'Enough, do it',
    askHint: 'Swipe — choose · Tap — answer',
    /** После 3-го вопроса (F30-3): остальное бэкенд додумывает, уточнять — на телефоне. */
    rest: ['I will fill in the rest', 'Want to refine it? Use the phone'],
    restHint: 'Tap — go on',
    /** Меню найма под «Понял так». */
    hire: ['Hire', 'Adjust', 'Cancel'],
    /** Без пробного прогона нанять нельзя (F30-4): меню без «Нанять» и тусклая причина вместо строки прогона. */
    hireNoTrial: ['Adjust', 'Cancel'],
    noTrial: {
      telegram_off: 'Not checked — connect Telegram',
      model: 'Not checked — try again',
      empty: 'Not checked — no messages in 7 days',
    },
    /** Тост после найма: персонаж и строка. */
    hired: (name: string): string => `“${fit(name, BUDGET.from)}” joined the team`,
  },
  /** F23: тост передачи дела (S17); фраза «Inbox handed the task to Errands» приходит с бэкенда. */
  handoff: {
    title: 'Task handed over',
    calendar: 'Calendar',
    promises: 'Promises',
  },
  remembered: {
    title: (name: string): string => `Remembered for “${fit(name, BUDGET.line - 22)}”`,
    /** Фраза бэкенда ≤ 46. */
    what: (text: string): string => fit(text, BUDGET.line),
  },
  /** S8: чек «что ушло» (glasses-ux-v2 §3 S8). */
  receipt: {
    header: (agent: string): string => fit(`${agent} · receipt`, BUDGET.header),
    /** Кому, во сколько, прочитано ли (нет данных — без последнего). */
    who: (target: string, time: string, read?: boolean): string =>
      [`To: ${fit(target, WHO_NAME)}`, time, read === undefined ? '' : read ? 'read' : 'not read']
        .filter(Boolean)
        .join(' · '),
    loading: 'Loading…',
    missing: 'Receipt not available',
    /** Длинный чек листается свайпом: подсказка про свайп только когда страниц больше одной. */
    hint: (paged: boolean): string =>
      paged ? 'Swipe — read on · Double tap — back' : 'Double tap — back',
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
    /** Только на CARD Входящих и на S4: режим списка; текущий помечен ●. */
    importance: (on: boolean): string => `By importance${on ? ' ●' : ''}`,
    people: (on: boolean): string => `By people${on ? ' ●' : ''}`,
    /** Только на CARD Входящих (F27). SDK: имя пункта ≤ 32 байт UTF-8, поэтому короче, чем в ux («Больше не читать этот чат»). */
    stopReading: 'Stop reading chat',
  },
  /** S4: Входящие по людям (glasses-ux-v2 §3). */
  people: {
    title: 'Inbox · by people',
    /** Строка отправителя: курсор ▶, имя и одна фраза сути; всё в BUDGET.line. */
    row: (selected: boolean, name: string, gist: string, px: number): string => {
      // Суть, что начинается с имени («Sam спрашивает…»), имя не повторяет.
      const named = gist.toLowerCase().startsWith(name.toLowerCase())
      const head = mark(selected) + (named ? '' : `${fit(name, 20)} — `)
      return head + fitPx(gist, px - textPx(head))
    },
    hint: 'Tap — open · Hold — mode',
  },
}

type Copy = typeof en

const ru: Copy = {
  common: {
    emojiOnly: '(эмодзи)',
  },
  idle: {
    header: (paused) => (paused ? 'Helmi · пауза' : 'Helmi'),
    clock: en.idle.clock,
    waiting: (n) => `Ждут тебя: ${n}`,
    incoming: (n, from) =>
      n <= 0
        ? ''
        : n === 1 && from
          ? `${fit(from, BUDGET.from)} пишет…`
          : n === 1
            ? 'Читаю сообщения…'
            : `Читаю сообщения: ${n}`,
    tapToReview: '▶ Тап — разобрать',
    holdToCommand: 'Держи — сказать агенту',
    footer: (doneToday, tgOk, calOk) =>
      `Сделано: ${doneToday} · Telegram ${tgOk ? '●' : '○'} · Календарь ${calOk ? '●' : '○'}`,
    aiDown: 'ИИ не подключён',
    tgDown: 'Войди в Telegram на телефоне',
    tile: en.idle.tile,
    more: (n) => `Ещё ${n}`,
    cursor: en.idle.cursor,
    moreTitle: 'Ещё агенты',
    name: en.idle.name,
    // «Всё спокойно» шире колонки (131 px при 126): на плитке короткая форма, а не «Всё…».
    status: (line) => (/^Всё спокойно$/i.test(line.trim()) ? 'Спокойно' : en.idle.status(line)),
    statusFull: (line) =>
      /^Всё спокойно$/i.test(line.trim()) ? 'Спокойно' : en.idle.statusFull(line),
    hidden: (n) => `${n} скрыто`,
    newAgent: '+',
    newAgentLabel: 'Новый агент',
    newAgentRow: '+ Новый агент',
    hint: 'Тап — открыть · Держи — сказать',
    moreHint: 'Тап — открыть · Двойной тап — назад',
  },
  characters: {
    postman: 'Почтальон',
    negotiator: 'Дипломат',
    seller: 'Продажник',
    owl: 'Сводчик',
    scout: 'Разведчик',
    rookie: 'Новенький',
    secretary: 'Секретарь',
    archivist: 'Архивариус',
  },
  card: {
    meta: (pos, total, from, age) => metaLine(pos, total, '', from, age),
    metaTo: (pos, total, chat, age) => metaLine(pos, total, 'Кому: ', chat, age),
    photo: '[фото] ',
    proposal: en.card.proposal,
    title: 'Входящие',
    header: (age) => `Входящие · ${age}`,
    pos: (pos, total) => `${pos} из ${total}`,
    who: (from, to, photo, voice, noFrom = false) =>
      [
        noFrom ? '' : fit(from, sameChat(from, to) ? BUDGET.from : WHO_NAME),
        to !== null && !sameChat(from, to) ? `Кому: ${fit(to, WHO_NAME)}` : '',
      ]
        .filter(Boolean)
        .concat(voice ? ['голосовое'] : [])
        .concat(photo ? ['фото'] : [])
        .join(' · '),
    translated: {
      from: (lang) => `Перевод с ${(LANG_RU as Record<string, string>)[lang] ?? 'другого языка'}:`,
      forYou: 'Перевод для тебя:',
      note: (lang) => `перевод с ${(LANG_RU as Record<string, string>)[lang] ?? 'другого языка'}`,
      draft: en.card.translated.draft,
    },
    moreLines: (n) => `… ещё ${n} ${plural(n, 'строка', 'строки', 'строк')}`,
    hint: 'Тап — отправить · Свайп — дальше',
    hintLast: 'Тап — отправить',
    heroHeader: en.card.heroHeader,
    posShort: en.card.posShort,
    reply: (text) => `Отвечу: «${text}»`,
    replyLead: 'Отвечу:',
    replyQuote: en.card.replyQuote,
    act: {
      send: 'Отправить',
      do: 'Сделать',
      edit: 'Сказать иначе',
      later: 'Позже',
      whole: 'Целиком',
      back: 'Назад',
    },
    pick: en.card.pick,
    gap: en.card.gap,
    gapWide: en.card.gapWide,
    hintFull: 'Тап — отправить · Двойной тап — назад',
    hintDoLast: 'Тап — сделать',
    hintMore: (page, total) => `Свайп — дочитать · ${page}/${total}`,
    hintDo: 'Тап — сделать · Свайп — дальше',
    hintErrand: 'Тап — да · Двойной тап — назад',
    catchUp: { act: '▶ Разобрать?', hint: 'Тап — да · Двойной тап — пропустить' },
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
      'tg.send_message': 'сообщение',
      'tg.send_link': 'ссылка',
      'cal.create_event': 'встреча',
      'gmail.send': 'письмо',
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
    newAgent: 'Скажи, какой агент нужен',
    level: en.listening.level,
  },
  thinking: {
    title: 'Думаю…',
    step: en.thinking.step,
    still: 'Всё ещё думаю…',
    working: (what) => `● Готовлю: ${fit(what, BUDGET.gist)}`,
  },
  done: {
    title: 'Готово',
    hint: 'Двойной тап — на главный',
    sentTo: (name) => `Отправлено: ${fit(name, BUDGET.from)}`,
    event: (when) => `Встреча: ${fit(when, BUDGET.from)}`,
    when: (day, time) => `${day}, ${time}`,
  },
  sending: {
    to: (chat) => `■ Отправлено: ${fit(chat, BUDGET.from)}`,
    toPage: (chat, page, total) => `■ Отправлено: ${fit(chat, BUDGET.from)} · ${page}/${total}`,
    cancelling: (chat, page = 0, total = 0) =>
      `■ Отмена: ${fit(chat, BUDGET.from)}${total > 1 ? ` · ${page}/${total}` : ''}`,
    countdown: (n) => `Тап — отменить · ${n}`,
    late: (n) => `Отправляю… ${n}`,
    now: 'Отправляю…',
    undone: 'Отменил, ничего не ушло',
    undoing: 'Отменяю…',
  },
  failed: {
    title: 'Ошибка',
    undoFailed: 'Не удалось отменить, отправляю',
    unknown: 'Не получилось, попробуй ещё раз',
    /** Причины `card.failed.error` по узнанной фразе бэкенда (`FAIL_SIGNS`); неизвестная → `unknown`. */
    reasons: {
      tgUnavailable: 'Telegram не отвечает',
      tgOff: 'Telegram не подключён',
      googleOff: 'Google не подключён',
      chatNotAllowed: 'Нет доступа к этому чату',
      calFailed: 'Календарь не отвечает',
      notSupported: 'Так пока не умею',
      sendFailed: 'Не отправилось, попробуй ещё раз',
      sendUnsure: 'Не уверен, что ушло, проверь Telegram',
      sentPart: 'Отправлена только часть',
      aiOff: 'ИИ не подключён',
      paused: 'Агент на паузе',
      aiDown: 'ИИ не отвечает',
      timeout: 'Слишком долго',
    },
    noSpeech: 'Не расслышал, удерживай и говори',
    photoUnavailable: 'Фото недоступно',
    splitUnavailable: 'Не удалось разделить',
    stale: 'Карточка изменилась',
    draftGone: 'Черновик устарел, скажи ещё раз',
    timeout: 'Слишком долго',
    notSent: 'Не отправлено',
    offline: 'Нет связи',
    retry: '▶ Повторить?',
    retryHint: 'Тап — повторить · Двойной тап — закрыть',
    micUnavailable: 'Микрофон недоступен',
    paused: 'Агент на паузе',
    aiOff: 'ИИ не подключён',
    reason: en.failed.reason,
  },
  offline: {
    title: '○ Нет связи',
    retrying: 'Переподключаюсь…',
    hint: 'Двойной тап — закрыть',
  },
  pairing: {
    ask: 'Открой Helmi на телефоне и введи код',
    code: en.pairing.code,
    waiting: 'Жду код…',
  },
  stopped: 'Больше не читаю этот чат',
  rule: '━',
  /** Текстовые знаки на месте глифов-картинок, пока PNG нет (набор знаков, которые рисует шрифт очков). */
  glyph: { waiting: '●', handoff: '▶', check: '■', clock: '○', lock: '□' },
  resting: {
    now: 'Helmi отдыхает до завтра',
    limit: 'Дневной лимит исчерпан',
    bot: 'Важное придёт в бот',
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
    hiddenCaption: 'скрыл сегодня',
    hiddenSub: 'не требуют тебя',
    hiddenToday: (n) =>
      `Сегодня скрыл ${n} ${plural(n, 'сообщение, которое не требует', 'сообщения, которые не требуют', 'сообщений, которые не требуют')} тебя.`,
    itemHeader: en.agent.itemHeader,
    chain: (from, to, step) =>
      fit(
        [
          from,
          to,
          ...(step >= 3 ? [ru.handoff.calendar] : []),
          ...(step >= 4 ? [ru.handoff.promises] : []),
        ].join(' · '),
        BUDGET.line,
      ),
    act: en.agent.act,
    did: { receipt: 'Что ушло', note: 'Понял', act: 'Сделать' },
    nowDone: en.agent.nowDone,
    receipt: 'Тап — показать, что ушло',
    hint: {
      list: 'Тап — открыть · Держи — сказать агенту',
      act: 'Тап — да · Держи — сказать иначе',
      back: 'Двойной тап — назад',
      note: 'Тап — понял',
      unavailable: 'Пока недоступно',
    },
    prompter: {
      pos: (n, total) => `${n} из ${total}`,
      head: (label, n, total) => `${label} · ${n} из ${total}`,
      hint: (last) =>
        last ? 'Держи — репетиция вслух' : 'Свайп — дальше · Держи — репетиция вслух',
    },
  },
  newAgent: {
    header: (name) => `Новый агент · «${fit(name, BUDGET.header - 16)}»`,
    gotIt: 'Понял так',
    assumed: '',
    bullet: '•',
    trialOf: (scanned) =>
      `из ${scanned === undefined ? 'последних сообщений' : `${scanned} последних`} — сработал бы`,
    trial: (n, scanned) => `${n} ${ru.newAgent.trialOf(scanned)}`,
    createdHint: 'Настроить подробно — в телефоне',
    pick: (selected, label) => `${selected ? '▶ ' : '   '}${label}`,
    skip: 'Пропустить',
    enough: 'Хватит, делай',
    askHint: 'Свайп — выбрать · Тап — ответить',
    rest: ['Остальное додумаю', 'Хочешь — уточни на телефоне'],
    restHint: 'Тап — дальше',
    hire: ['Нанять', 'Поправить', 'Отмена'],
    hireNoTrial: ['Поправить', 'Отмена'],
    noTrial: {
      telegram_off: 'Не проверил — подключи Telegram',
      model: 'Не проверил — попробуй ещё раз',
      empty: 'Не проверил — за 7 дней сообщений нет',
    },
    hired: (name) => `«${fit(name, BUDGET.from)}» в команде`,
  },
  handoff: {
    title: 'Передача дела',
    calendar: 'Календарь',
    promises: 'Обещания',
  },
  remembered: {
    title: (name) => `Запомнил для «${fit(name, BUDGET.line - 22)}»`,
    what: en.remembered.what,
  },
  receipt: {
    header: (agent) => fit(`${agent} · чек`, BUDGET.header),
    who: (target, time, read) =>
      [
        `Кому: ${fit(target, WHO_NAME)}`,
        time,
        read === undefined ? '' : read ? 'прочитано' : 'не прочитано',
      ]
        .filter(Boolean)
        .join(' · '),
    loading: 'Загружаю…',
    missing: 'Чек недоступен',
    hint: (paged) => (paged ? 'Свайп — дочитать · Двойной тап — назад' : 'Двойной тап — назад'),
  },
  menu: {
    command: 'Команда',
    pause: 'Пауза агента',
    resume: 'Снять паузу',
    clear: 'Очистить очередь',
    refresh: 'Обновить',
    look: 'Показать фото ИИ',
    split: 'Разделить',
    importance: (on) => `По важности${on ? ' ●' : ''}`,
    people: (on) => `По людям${on ? ' ●' : ''}`,
    stopReading: 'Не читать чат',
  },
  people: {
    title: 'Входящие · по людям',
    row: en.people.row,
    hint: 'Тап — открыть · Держи — режим',
  },
}

/**
 * Псевдолокаль `xx` (docs/product/i18n.md §4): все фразы en, +40 % длины и `[!!…!!]`. Для превью и тестов:
 * экран, который в xx не влезает, не влезет и в язык с длинными словами. Часы и символьные ряды не трогаем.
 */
export const pseudo = (s: string): string =>
  s === '' ? s : `[!!${s}${'~'.repeat(Math.ceil(graphemes(s).length * 0.4))}!!]`

// menu: пункты контекстного меню режет SDK по 32 байтам, +40 % дали бы ложные обрезания.
const PSEUDO_SKIP = new Set(['clock', 'level', 'menu'])
function pseudoCopy(v: unknown, key = ''): unknown {
  if (PSEUDO_SKIP.has(key)) return v
  if (typeof v === 'string') return pseudo(v)
  if (typeof v === 'function') {
    const f = v as (...a: unknown[]) => unknown
    // Функции со строкой в аргументах собирают данные (имена, тексты): их не растягиваем, иначе тест
    // проверял бы чужие данные, а не наши фразы. Растягиваем те, что строят фразу из чисел и флагов.
    return (...a: unknown[]) =>
      a.some((x) => typeof x === 'string') ? f(...a) : pseudoCopy(f(...a))
  }
  if (v && typeof v === 'object' && !Array.isArray(v))
    return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, pseudoCopy(x, k)]))
  return v
}

/** Настоящие языки: по ним идут паритет и линтеры. `xx` — только `byLang`. */
export const dictionaries: Record<'en' | 'ru', Copy> = { en, ru }
// xx строим при первом обращении: на старте модуля budget.ts ещё не готов (циклический импорт).
let xx: Copy | undefined
const byLang = (lang: Lang): Copy =>
  lang === 'xx' ? (xx ??= pseudoCopy(en) as Copy) : dictionaries[lang]

export type Lang = 'en' | 'ru' | 'xx'

/** Словарь по языку, включая `xx`. */
export const dictOf = byLang

let current: Lang = config.lang
/** Язык интерфейса (F21-1): начальный — сборка, дальше — `Status.lang` с сервера (настройка на телефоне). */
export const getLang = (): Lang => current
export const setLang = (lang: Lang): void => {
  // Сборка в xx (превью): язык с сервера её не сбрасывает.
  if (config.lang === 'xx') return
  current = lang
}

/** Словарь текущего языка: каждое обращение `copy.x` читает его заново, поэтому смена языка видна сразу. */
export const copy: Copy = new Proxy({} as Copy, {
  get: (_, key: string | symbol) => byLang(current)[key as keyof Copy],
})

/** Тексты телефонного экрана плагина (не очков: бюджеты строк очков к ним не относятся). */
type PhoneCopy = Record<'loadFailed' | 'retry' | 'signinBusy' | 'signinFull', string>
const phoneDicts: Record<'en' | 'ru', PhoneCopy> = {
  en: {
    loadFailed: "Couldn't load the page. Check your connection.",
    retry: 'Try again',
    signinBusy: 'Too many sign-ins right now. Wait a minute and open Helmi again.',
    signinFull: "Helmi can't take new users today. Try again tomorrow.",
  },
  ru: {
    loadFailed: 'Не удалось загрузить страницу. Проверь связь.',
    retry: 'Повторить',
    signinBusy: 'Сейчас слишком много входов. Подожди минуту и открой Helmi снова.',
    signinFull: 'Сегодня Helmi не берёт новых пользователей. Попробуй завтра.',
  },
}

/** Словарь телефонного экрана текущего языка (`xx` — как en). */
export const phoneCopy = (): PhoneCopy => phoneDicts[current === 'ru' ? 'ru' : 'en']
