import { BUDGET, fit } from './lib/budget'

/** Все строки очков. Бюджеты длины — docs/product/glasses-ux.md. Знаки ✓ ✕ ʻ в шрифте очков не рисуются. */
export const copy = {
  root: {
    title: 'Nod',
    hint: 'Your agent does the work.\nYou just nod.',
  },
  idle: {
    header: (paused: boolean) => (paused ? 'NOD  ○ paused' : 'NOD  ● live'),
    waiting: (n: number) => `${n} waiting`,
    tapToReview: '▶ Tap to review',
    holdToCommand: 'Hold to give a command',
    footer: (doneToday: number, tgOk: boolean, calOk: boolean) =>
      `${doneToday} done today · TG ${tgOk ? '●' : '○'} · CAL ${calOk ? '●' : '○'}`,
  },
  card: {
    meta: (pos: number, total: number, from: string, age: string) =>
      `${pos}/${total} · ${fit(from, BUDGET.from)} · ${age}`,
    proposal: (text: string) => `▶ ${fit(text, BUDGET.proposal)}`,
    hint: 'tap: do it · 2×: skip · swipe: next',
  },
  listening: {
    title: '● Listening…',
    release: 'release to send',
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
  offline: {
    title: "Can't reach Nod",
    retrying: 'retrying…',
  },
  pairing: {
    title: 'Pair Nod',
    open: (url: string) => `Open ${fit(url, BUDGET.url)} on your laptop`,
    code: (code: string) => `Code: ${fit(code, BUDGET.code)}`,
  },
  menu: {
    command: 'Command',
    pause: 'Pause agent',
    resume: 'Resume agent',
    clear: 'Clear queue',
    refresh: 'Refresh',
  },
} as const
