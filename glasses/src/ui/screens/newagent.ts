import type { AgentDraft } from '../../api/types'
import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { fit, fitWords, graphemes } from '../../lib/budget'
import { avatarOf, heroCharacter } from '../characters'
import { CARD_LINE, wrapLines } from '../reply'
import {
  COL,
  heroImage,
  heroLabel,
  join,
  menuRow,
  type ContainerSpec,
  type ImageSpec,
  type PageSpec,
} from './page'

type Assumed = AgentDraft['assumed'][number]

/** Какие поля анкеты стоят за какой строкой «Понял так»: любое додуманное → пометка у строки. */
const BEHIND: Record<keyof AgentDraft['understood'], Assumed[]> = {
  where: ['scope', 'triggers'],
  does: ['instruction', 'allowed_actions', 'icon_key'],
  calls: ['when_to_call', 'display_mode'],
}

/** Строк экрана на одну строку пересказа: 3 × 2 = 6 строк в колонке (≈ 27 px на строку). */
const ROW_LINES = 2

/** Строка пересказа: переносится по словам на ≤ ROW_LINES строк по BUDGET.line; не влезло — режем по слову с «…», пометка остаётся. */
function row(text: string, mark: string): string {
  const wrap = (t: string): string[] => wrapLines(t + mark, CARD_LINE).map((l) => l.trimEnd())
  let max = CARD_LINE * ROW_LINES - graphemes(mark).length
  let out = wrap(text)
  while (out.length > ROW_LINES && max > 1) out = wrap(fitWords(text, max--))
  return out.join('\n')
}

/** Новенький с «?» слева на вопросах анкеты; после «Понял так» — персонаж самого агента. */
const rookie = (): ImageSpec => heroImage('rookie')

/** Строки списка: ▶ на выбранной; меняется только текст (textContainerUpgrade, картинка не пересылается). */
const list = (labels: string[], at: number): string =>
  join(...labels.map((l, k) => copy.newAgent.pick(k === at, l)))

/** Верх меню найма (menuRow по умолчанию). */
const MENU_Y = 244

const BOX = { ...COL, padding: 1, capture: false } as const

/** Шапка колонки: «Новый агент · «имя»». */
const header = (s: AppState): ContainerSpec => ({
  ...BOX,
  id: 1,
  name: 'hdr',
  y: 6,
  h: 30,
  content: copy.newAgent.header(s.draft?.spec.name ?? ''),
  brightness: 2,
})

/** Подсказка внизу колонки; ловит ввод на шагах без меню. */
const hint = (content: string): ContainerSpec => ({
  ...BOX,
  id: 4,
  name: 'hint',
  y: 250,
  h: 30,
  content,
  capture: true,
  brightness: 1,
})

/** S11': вопрос анкеты — персонаж слева, вопрос и варианты списком, «Пропустить», «Хватит, делай». */
function askScreen(s: AppState): PageSpec {
  const q = s.draft?.questions[s.interview?.q ?? 0]
  const labels = [
    ...(q?.options.map((o) => o.label) ?? []),
    copy.newAgent.skip,
    copy.newAgent.enough,
  ]
  return {
    menu: false,
    images: [rookie()],
    containers: [
      header(s),
      { ...BOX, id: 2, name: 'lead', y: 36, h: 60, content: q?.text ?? '', brightness: 4 },
      // до 5 строк (3 варианта + «Пропустить» + «Хватит, делай») по ≈ 27 px
      {
        ...BOX,
        id: 3,
        name: 'body',
        y: 98,
        h: 150,
        content: list(labels, s.interview?.cursor ?? 0),
        brightness: 3,
      },
      heroLabel(copy.characters.rookie),
      hint(copy.newAgent.askHint),
    ],
  }
}

/** S11': после 3-го вопроса (F30-3) — «Остальное додумаю. Хочешь — уточни на телефоне». */
function restScreen(s: AppState): PageSpec {
  return {
    menu: false,
    images: [rookie()],
    containers: [
      header(s),
      {
        ...BOX,
        id: 3,
        name: 'body',
        y: 60,
        h: 112,
        content: join(...copy.newAgent.rest),
        brightness: 4,
      },
      heroLabel(copy.characters.rookie),
      hint(copy.newAgent.restHint),
    ],
  }
}

/**
 * S11': «Понял так» без заголовка и без шапки. Слева персонаж агента (герой или собранный аватар) и под ним тусклая
 * сноска про «~»; справа три строки (додуманное с «~» в конце), акцентом — пробный прогон по последним
 * сообщениям (если бэкенд его посчитал), внизу меню найма.
 */
export function newAgentScreen(s: AppState): PageSpec {
  if (s.interview?.step === 'ask') return askScreen(s)
  if (s.interview?.step === 'rest') return restScreen(s)
  const d = s.draft
  const av = avatarOf(d?.persona)
  const rows = (['where', 'does', 'calls'] as const).map((k) =>
    row(
      d?.understood[k] ?? '',
      BEHIND[k].some((a) => d?.assumed.includes(a) === true) ? copy.newAgent.assumed : '',
    ),
  )
  const body = join(...rows)
  const bodyH = 27 * body.split('\n').length + 3
  const guessed = d?.assumed.length ? copy.newAgent.assumedNote : ''
  const trial = d?.trial ? copy.newAgent.trial(d.trial.count) : ''
  // Сноска про «~» — тусклая строка под пунктами, если до меню остаётся место (пробный прогон — после неё);
  // иначе (длинные пункты + прогон) уходит под имя персонажа в левую колонку.
  const noteLines = wrapLines(guessed, CARD_LINE).map((l) => l.trimEnd())
  const noteH = guessed === '' ? 0 : 27 * noteLines.length + 3
  const trialH = trial === '' ? 0 : 57
  const inColumn = 8 + bodyH + noteH + trialH <= MENU_Y
  const note =
    guessed === ''
      ? []
      : inColumn
        ? [
            {
              ...BOX,
              id: 10,
              name: 'guess',
              y: 8 + bodyH,
              h: noteH,
              content: noteLines.join('\n'),
              brightness: 1,
            },
          ]
        : [
            {
              id: 10,
              name: 'guess',
              x: 8,
              y: 178,
              w: 144,
              h: 84,
              content: guessed,
              capture: false,
              brightness: 1,
              padding: 1,
            },
          ]
  return {
    menu: false,
    images: [heroImage(av.character, 'idle', 'bright', av.built)],
    containers: [
      { ...BOX, id: 3, name: 'body', y: 8, h: bodyH, content: body, brightness: 3 },
      ...note,
      ...(trial !== ''
        ? [
            {
              ...BOX,
              id: 2,
              name: 'lead',
              y: 8 + bodyH + (inColumn ? noteH : 0),
              h: trialH,
              content: trial,
              brightness: 4,
            },
          ]
        : []),
      // Под картинкой имя нанимаемого агента: шапки «Новый агент · …» в колонке нет, строк не хватает на прогон.
      heroLabel(fit(d?.spec.name ?? '', 16)),
      ...menuRow(copy.newAgent.hire, s.interview?.cursor ?? 0),
    ],
  }
}

/** Тост после найма: персонаж, который достался агенту (радостный кадр, если есть), и «<имя> в команде». */
export function createdScreen(s: AppState): PageSpec {
  const name = heroCharacter(s.hired?.hero ?? null)
  const built = s.hired?.built
  return {
    menu: false,
    images: [heroImage(name, name === 'rookie' ? 'idle' : 'happy', 'bright', built)],
    containers: [
      {
        id: 1,
        name: 'main',
        ...COL,
        y: 60,
        h: 88,
        content: join(copy.newAgent.hired(s.hired?.name ?? ''), copy.newAgent.createdHint),
        capture: true,
        brightness: 4,
        padding: 4,
      },
      heroLabel(built ? (s.hired?.name ?? '') : copy.characters[name]),
    ],
  }
}
