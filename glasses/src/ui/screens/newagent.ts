import type { AgentDraft } from '../../api/types'
import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { config } from '../../config'
import { bigTextSupported } from '../../lib/bigtext'
import { FRAME, FRAME_BOTTOM, FRAME_CHAR, type FrameModel } from '../../lib/frame'
import { fit, fitWords, graphemes } from '../../lib/budget'
import { avatarOf, heroCharacter } from '../characters'
import { CARD_LINE, wrapLines } from '../reply'
import {
  TONE,
  COL,
  bigText,
  caps,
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
  does: ['instruction', 'allowed_actions', 'icon_key', 'rules'],
  calls: ['when_to_call', 'display_mode'],
}

/** Строк экрана на одну строку пересказа: 3 × 2 = 6 строк в колонке (≈ 27 px на строку). */
const ROW_LINES = 2

/** Строка пересказа: переносится по словам на ≤ ROW_LINES строк по BUDGET.line; не влезло — режем по слову с «…», пометка остаётся. */
function row(text: string, mark: string): string {
  const wrap = (t: string): string[] => wrapLines(t + mark, CARD_LINE).map((l) => l.trimEnd())
  const out = wrap(text)
  if (out.length <= ROW_LINES) return out.join('\n')
  // Самый длинный обрезок по слову, который влезает в ROW_LINES строк: двоичный поиск по числу знаков.
  let lo = 1
  let hi = graphemes(text).length - 1
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2)
    if (wrap(fitWords(text, mid)).length <= ROW_LINES) lo = mid
    else hi = mid - 1
  }
  return wrap(fitWords(text, lo)).join('\n')
}

/** Новенький с «?» слева на вопросах анкеты; после «Понял так» — персонаж самого агента. */
const rookie = (): ImageSpec => heroImage('rookie')

/** Строки списка: ▶ на выбранной; меняется только текст (textContainerUpgrade, картинка не пересылается). */
const list = (labels: string[], at: number): string =>
  join(...labels.map((l, k) => copy.newAgent.pick(k === at, l)))

/** Верх меню найма (menuRow по умолчанию). */
const MENU_Y = 244

/** Высота картинки с крупным прогоном (288 × 96). */
const BIG_H = 96

const BOX = { ...COL, padding: 1, capture: false } as const

/** Меню найма: без пробного прогона «Нанять» нет (F30-4). */
const hireLabels = (d: AppState['draft']): string[] =>
  d?.trial_error ? copy.newAgent.hireNoTrial : copy.newAgent.hire

/** Шапка колонки: «Новый агент · «имя»». */
const header = (s: AppState): ContainerSpec => ({
  ...BOX,
  id: 1,
  name: 'hdr',
  y: 6,
  h: 30,
  content: copy.newAgent.header(s.draft?.spec.name ?? ''),
  brightness: TONE.head,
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
  brightness: TONE.hint,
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
      { ...BOX, id: 2, name: 'lead', y: 36, h: 60, content: q?.text ?? '', brightness: TONE.body },
      // до 5 строк (3 варианта + «Пропустить» + «Хватит, делай») по ≈ 27 px
      {
        ...BOX,
        id: 3,
        name: 'body',
        y: 98,
        h: 150,
        content: list(labels, s.interview?.cursor ?? 0),
        brightness: TONE.draft,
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
        brightness: TONE.body,
      },
      heroLabel(copy.characters.rookie),
      hint(copy.newAgent.restHint),
    ],
  }
}

/**
 * ЭКСПЕРИМЕНТ (`?s11=img`): «Понял так» одним кадром 576×288 (персонаж, шапка, пункты, прогон), который режется
 * на 4 тайла 288×144 (предел SDK). Меню найма — обычные текстовые контейнеры поверх нижних тайлов: низ кадра
 * (y ≥ 224) чёрный. Порядок чтения сверху вниз; тексты и «~» те же, что в текстовой версии.
 */
export function hireImageScreen(s: AppState): PageSpec {
  const d = s.draft
  const av = avatarOf(d?.persona)
  const frame: FrameModel = {
    head: caps(copy.newAgent.header(d?.spec.name ?? '')),
    title: copy.newAgent.gotIt,
    bullet: copy.newAgent.bullet,
    bullets: (['where', 'does', 'calls'] as const).map(
      (k) =>
        (d?.understood[k] ?? '') +
        (BEHIND[k].some((a) => d?.assumed.includes(a) === true) ? copy.newAgent.assumed : ''),
    ),
    ...(d?.trial && {
      trial: {
        n: String(d.trial.count),
        unit: copy.newAgent.trialUnit(d.trial.count),
        sub: copy.newAgent.trialSub,
      },
    }),
    ...(d?.trial_error && { reason: copy.newAgent.noTrial[d.trial_error] }),
    name: fit(d?.spec.name ?? '', 16),
    ...(d?.assumed.length && { note: copy.newAgent.assumedNote }),
    char: {
      ref: { name: av.character, frame: 'idle', size: FRAME_CHAR.size },
      ...(av.built && { built: av.built }),
    },
  }
  const tiles = [
    { x: 0, y: 0 },
    { x: FRAME.tile.w, y: 0 },
    { x: 0, y: FRAME.tile.h },
    { x: FRAME.tile.w, y: FRAME.tile.h },
  ]
  return {
    menu: false,
    images: tiles.map((tile, k) => ({
      id: 1 + k,
      name: `frame${k}`,
      ...tile,
      w: FRAME.tile.w,
      // Нижние тайлы — только до меню (y < FRAME_BOTTOM): симулятор рисует картинки поверх текста, и
      // тайл 288×144 закрывал меню «Нанять / Поправить / Отмена». Ниже FRAME_BOTTOM кадр всё равно чёрный.
      h: Math.min(FRAME.tile.h, FRAME_BOTTOM - tile.y),
      frame,
      tile,
      tone: 'bright' as const,
    })),
    containers: menuRow(hireLabels(d), s.interview?.cursor ?? 0, MENU_Y),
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
  if (config.s11Img && bigTextSupported()) return hireImageScreen(s)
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
  const noTrial = d?.trial_error ? copy.newAgent.noTrial[d.trial_error] : ''
  const trial = d?.trial ? copy.newAgent.trial(d.trial.count) : noTrial
  // Сноска про «~» — одна тусклая строка колонки под пунктами (пробный прогон — после неё). Не влезает до меню —
  // её нет, «~» остаётся у пунктов: левее колонки текста быть не должно.
  const noteH = 30
  // Прогон крупно картинкой (canvas), если она влезает под пункты до меню; иначе обычный текст.
  const imgFits = d?.trial !== undefined && bigTextSupported() && 8 + bodyH + BIG_H <= MENU_Y
  const trialH = trial === '' ? 0 : imgFits ? BIG_H : 57
  const note =
    guessed !== '' && 8 + bodyH + noteH + trialH <= MENU_Y
      ? [
          {
            ...BOX,
            id: 10,
            name: 'guess',
            y: 8 + bodyH,
            h: noteH,
            content: guessed,
            brightness: TONE.hint,
          },
        ]
      : []
  const leadY = 8 + bodyH + (note.length > 0 ? noteH : 0)
  const lead: ContainerSpec = {
    ...BOX,
    id: 2,
    name: 'lead',
    y: leadY,
    h: trialH,
    content: trial,
    brightness: noTrial === '' ? TONE.body : TONE.hint,
  }
  const big = imgFits
    ? bigText(
        { id: 31, name: 'trial', x: COL.x, y: leadY, w: 288, h: BIG_H, content: trial, px: 28 },
        'bright',
        lead,
      )
    : { container: lead }
  return {
    menu: false,
    images: [
      heroImage(av.character, 'idle', 'bright', av.built),
      ...('image' in big ? [big.image] : []),
    ],
    containers: [
      { ...BOX, id: 3, name: 'body', y: 8, h: bodyH, content: body, brightness: TONE.draft },
      ...note,
      ...(trial !== '' && 'container' in big ? [big.container] : []),
      // Под картинкой имя нанимаемого агента: шапки «Новый агент · …» в колонке нет, строк не хватает на прогон.
      heroLabel(fit(d?.spec.name ?? '', 16)),
      ...menuRow(hireLabels(d), s.interview?.cursor ?? 0),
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
        brightness: TONE.body,
        padding: 4,
      },
      heroLabel(built ? (s.hired?.name ?? '') : copy.characters[name]),
    ],
  }
}
