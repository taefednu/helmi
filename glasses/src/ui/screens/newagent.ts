import type { AgentDraft } from '../../api/types'
import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { BUDGET, fitWords, graphemes } from '../../lib/budget'
import { wrapLines } from '../reply'
import { heroCharacter } from '../characters'
import { join, type ImageSpec, type PageSpec } from './page'

type Assumed = AgentDraft['assumed'][number]

/** Какие поля анкеты стоят за какой строкой «Понял так»: любое додуманное → пометка у строки. */
const BEHIND: Record<keyof AgentDraft['understood'], Assumed[]> = {
  where: ['scope', 'triggers'],
  does: ['instruction', 'allowed_actions', 'icon_key'],
  calls: ['when_to_call', 'display_mode'],
}

/** Строк экрана на одну строку пересказа: 3 × 2 = 6 строк в теле 176 px (≈ 27 px на строку). */
const ROW_LINES = 2

/** Строка пересказа: переносится по словам на ≤ ROW_LINES строк по BUDGET.line; не влезло — режем по слову с «…», пометка остаётся. */
function row(text: string, mark: string): string {
  const wrap = (t: string): string[] => wrapLines(t + mark).map((l) => l.trimEnd())
  let max = BUDGET.line * ROW_LINES - graphemes(mark).length
  let out = wrap(text)
  while (out.length > ROW_LINES && max > 1) out = wrap(fitWords(text, max--))
  return out.join('\n')
}

/** Новенький с «?» слева: 128×128 на вопросах, 64×64 над «Понял так» (иначе строки пересказа не влезут). */
const rookie = (size: 64 | 128, x: number, y: number): ImageSpec => ({
  id: 9,
  name: 'rookie',
  x,
  y,
  w: size,
  h: size,
  character: { name: 'rookie', frame: 'idle', size },
  tone: 'bright',
})

/** Колонка текста правее персонажа 128×128. */
const COL = { x: 140, w: 436 } as const

/** Строки списка: ▶ на выбранной; меняется только текст (textContainerUpgrade, картинка не пересылается). */
const list = (labels: string[], at: number): string =>
  join(...labels.map((l, k) => copy.newAgent.pick(k === at, l)))

/** S11': вопрос анкеты — персонаж слева, вопрос и варианты списком, «Пропустить», «Хватит, делай». */
function askScreen(s: AppState): PageSpec {
  const q = s.draft?.questions[s.interview?.q ?? 0]
  const labels = [
    ...(q?.options.map((o) => o.label) ?? []),
    copy.newAgent.skip,
    copy.newAgent.enough,
  ]
  const box = { padding: 1, capture: false } as const
  return {
    menu: false,
    images: [rookie(128, 4, 40)],
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        x: 0,
        y: 0,
        w: 576,
        h: 36,
        content: copy.newAgent.header(s.draft?.spec.name ?? ''),
        brightness: 2,
      },
      { ...box, ...COL, id: 2, name: 'lead', y: 40, h: 60, content: q?.text ?? '', brightness: 4 },
      // до 5 строк (3 варианта + «Пропустить» + «Хватит, делай») по ≈ 27 px
      {
        ...box,
        ...COL,
        id: 3,
        name: 'body',
        y: 100,
        h: 150,
        content: list(labels, s.interview?.cursor ?? 0),
        brightness: 3,
      },
      {
        ...box,
        id: 4,
        name: 'hint',
        x: 0,
        y: 252,
        w: 576,
        h: 36,
        content: copy.newAgent.askHint,
        capture: true,
        brightness: 1,
      },
    ],
  }
}

/** S11': после 3-го вопроса (F30-3) — «Остальное додумаю. Хочешь — уточни на телефоне». */
function restScreen(s: AppState): PageSpec {
  const box = { padding: 1, capture: false } as const
  return {
    menu: false,
    images: [rookie(128, 4, 40)],
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        x: 0,
        y: 0,
        w: 576,
        h: 36,
        content: copy.newAgent.header(s.draft?.spec.name ?? ''),
        brightness: 2,
      },
      {
        ...box,
        ...COL,
        id: 3,
        name: 'body',
        y: 60,
        h: 112,
        content: join(...copy.newAgent.rest),
        brightness: 4,
      },
      {
        ...box,
        id: 4,
        name: 'hint',
        x: 0,
        y: 252,
        w: 576,
        h: 36,
        content: copy.newAgent.restHint,
        capture: true,
        brightness: 1,
      },
    ],
  }
}

/** S11: «Новый агент · «имя»», «Понял так:», три строки (додуманное с пометкой), меню найма. */
export function newAgentScreen(s: AppState): PageSpec {
  if (s.interview?.step === 'ask') return askScreen(s)
  if (s.interview?.step === 'rest') return restScreen(s)
  const d = s.draft
  const box = { x: 0, w: 576, capture: false, padding: 4 } as const
  const rows = (['where', 'does', 'calls'] as const).map((k) =>
    row(
      d?.understood[k] ?? '',
      BEHIND[k].some((a) => d?.assumed.includes(a) === true) ? copy.newAgent.assumed : '',
    ),
  )
  return {
    menu: false,
    images: [rookie(64, 4, 2)],
    containers: [
      {
        ...box,
        id: 1,
        name: 'hdr',
        x: 72,
        w: 504,
        y: 0,
        h: 36,
        content: copy.newAgent.header(d?.spec.name ?? ''),
        brightness: 2,
      },
      {
        ...box,
        id: 2,
        name: 'lead',
        x: 72,
        w: 504,
        y: 40,
        h: 32,
        padding: 1, // строка ≈ 27 px: при padding 4 в 32 px рисуется полоса прокрутки
        content: copy.newAgent.understood,
        brightness: 4,
      },
      { ...box, id: 3, name: 'body', y: 72, h: 176, content: join(...rows), brightness: 3 },
      {
        ...box,
        id: 4,
        name: 'hint',
        y: 252,
        h: 36,
        content: copy.newAgent.hireRow(s.interview?.cursor ?? 0),
        capture: true,
        brightness: 1,
      },
    ],
  }
}

/** Тост после найма: персонаж, который достался агенту (радостный кадр, если есть), и «<имя> в команде». */
export function createdScreen(s: AppState): PageSpec {
  const name = heroCharacter(s.hired?.hero ?? null)
  return {
    menu: false,
    images: [
      {
        id: 9,
        name: 'hero',
        x: 4,
        y: 80,
        w: 128,
        h: 128,
        character: { name, frame: name === 'rookie' ? 'idle' : 'happy', size: 128 },
        tone: 'bright',
      },
    ],
    containers: [
      {
        id: 1,
        name: 'main',
        ...COL,
        y: 100,
        h: 88,
        content: join(copy.newAgent.hired(s.hired?.name ?? ''), copy.newAgent.createdHint),
        capture: true,
        brightness: 4,
        padding: 4,
      },
    ],
  }
}
