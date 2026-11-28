import type { AgentDraft } from '../../api/types'
import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { bigTextSupported } from '../../lib/bigtext'
import { FRAME, FRAME_BOTTOM, FRAME_CHAR, type FrameModel } from '../../lib/frame'
import { fit, fitWords, graphemes } from '../../lib/budget'
import { avatarOf, characterOf, heroCharacter, type Avatar } from '../characters'
import { CARD_LINE, wrapLines } from '../reply'
import { bigPhrase, brand, heroPage, type Frame, type HeroSpec } from './layout'
import { TONE, heroImage, join, menuRow, type PageSpec } from './page'

/** Персонаж черновика: из persona; героя нет — тот, что плитка получит по icon_key после «Нанять» («?» только у rookie по данным). */
function draftAvatar(d: AppState['draft']): Avatar {
  const av = avatarOf(d?.persona)
  if (av.built || av.character !== 'rookie' || !d) return av
  return { character: characterOf({ id: '', icon_key: d.spec.icon_key }) }
}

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
const rookieHero = (): HeroSpec => ({
  image: heroImage('rookie'),
  label: copy.characters.rookie,
})

/** Строки списка: ▶ на выбранной; меняется только текст (textContainerUpgrade, картинка не пересылается). */
const list = (labels: string[], at: number): string =>
  join(...labels.map((l, k) => copy.newAgent.pick(k === at, l)))

/** Меню найма: без пробного прогона «Нанять» нет (F30-4). */
const hireLabels = (d: AppState['draft']): string[] =>
  d?.trial_error ? copy.newAgent.hireNoTrial : copy.newAgent.hire

/** Шапка кадра: «Новый агент · «имя»» и часы. */
const frame = (s: AppState, hero: HeroSpec): Frame & { hero: HeroSpec } => ({
  head: copy.newAgent.header(s.draft?.spec.name ?? ''),
  nowMs: s.nowMs,
  hero,
})

/** S11': вопрос анкеты — персонаж слева, вопрос и варианты списком, «Пропустить», «Хватит, делай». */
function askScreen(s: AppState): PageSpec {
  const q = s.draft?.questions[s.interview?.q ?? 0]
  const labels = [
    ...(q?.options.map((o) => o.label) ?? []),
    copy.newAgent.skip,
    copy.newAgent.enough,
  ]
  return heroPage(frame(s, rookieHero()), {
    // вопрос в две строки, ниже до пяти строк (3 варианта + «Пропустить» + «Хватит, делай»)
    blocks: [
      { name: 'lead', content: q?.text ?? '', tone: TONE.body, rows: 2 },
      {
        name: 'body',
        content: list(labels, s.interview?.cursor ?? 0),
        tone: TONE.draft,
        rows: 'fill',
      },
    ],
    hint: copy.newAgent.askHint,
  })
}

/** S11': после 3-го вопроса (F30-3) — «Остальное додумаю. Хочешь — уточни на телефоне». */
const restScreen = (s: AppState): PageSpec =>
  heroPage(frame(s, rookieHero()), {
    blocks: [{ name: 'body', content: join(...copy.newAgent.rest), tone: TONE.body, rows: 'fill' }],
    hint: copy.newAgent.restHint,
  })

/**
 * S11' с canvas: «Понял так» одним кадром 576×288 (персонаж, шапка, пункты, прогон), который режется
 * на 4 тайла 288×144 (предел SDK). Меню найма — обычные текстовые контейнеры поверх нижних тайлов: низ кадра
 * (y ≥ 224) чёрный. Порядок чтения сверху вниз; тексты и «~» те же, что в текстовой версии.
 */
export function hireImageScreen(s: AppState): PageSpec {
  const d = s.draft
  const av = draftAvatar(d)
  const frame: FrameModel = {
    head: copy.newAgent.header(d?.spec.name ?? ''),
    title: copy.newAgent.gotIt,
    bullet: copy.newAgent.bullet,
    bullets: (['where', 'does', 'calls'] as const).map(
      (k) =>
        (d?.understood[k] ?? '') +
        (BEHIND[k].some((a) => d?.assumed.includes(a) === true) ? copy.newAgent.assumed : ''),
    ),
    ...(d?.trial && {
      trial: { n: String(d.trial.count), caption: copy.newAgent.trialOf(d.trial.scanned) },
    }),
    ...(d?.trial_error && { reason: copy.newAgent.noTrial[d.trial_error] }),
    name: fit(d?.spec.name ?? '', 16),
    char: {
      ref: { name: av.character, frame: 'idle', size: FRAME_CHAR.size },
      ...(av.built && { built: av.built }),
    },
  }
  // Четыре тайла кадра: два ряда по два.
  const tiles = [0, 1, 2, 3].map((k) => ({
    x: (k % 2) * FRAME.tile.w,
    y: Math.floor(k / 2) * FRAME.tile.h,
  }))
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
    containers: menuRow(hireLabels(d), s.interview?.cursor ?? 0, FRAME_BOTTOM),
  }
}

/**
 * S11' без canvas: шапка с часами, слева персонаж агента, справа три строки (додуманное с «~» в конце), ниже одна
 * строка пробного прогона («4 из 20 последних — сработал бы») или причина, почему его нет; внизу меню найма.
 * С canvas экран один кадром-картинкой (hireImageScreen).
 */
export function newAgentScreen(s: AppState): PageSpec {
  if (s.interview?.step === 'ask') return askScreen(s)
  if (s.interview?.step === 'rest') return restScreen(s)
  if (bigTextSupported()) return hireImageScreen(s)
  const d = s.draft
  const av = draftAvatar(d)
  const rows = (['where', 'does', 'calls'] as const).map((k) =>
    row(
      d?.understood[k] ?? '',
      BEHIND[k].some((a) => d?.assumed.includes(a) === true) ? copy.newAgent.assumed : '',
    ),
  )
  const noTrial = d?.trial_error ? copy.newAgent.noTrial[d.trial_error] : ''
  const trial = d?.trial ? copy.newAgent.trial(d.trial.count, d.trial.scanned) : noTrial
  return heroPage(
    frame(s, {
      image: heroImage(av.character, 'idle', 'bright', av.built),
      label: fit(d?.spec.name ?? '', 16),
    }),
    {
      blocks: [
        { name: 'body', content: join(...rows), tone: TONE.draft },
        ...(trial === ''
          ? []
          : [
              {
                name: 'lead',
                content: trial,
                tone: noTrial === '' ? TONE.body : TONE.hint,
                rows: 1,
              },
            ]),
      ],
      menu: menuRow(hireLabels(d), s.interview?.cursor ?? 0),
    },
  )
}

/** Тост после найма: персонаж, который достался агенту (радостный кадр, если есть), и «<имя> в команде». */
export function createdScreen(s: AppState): PageSpec {
  const name = heroCharacter(s.hired?.hero ?? null)
  const built = s.hired?.built
  const phrase = copy.newAgent.hired(s.hired?.name ?? '')
  const lead = bigPhrase(phrase)
  return heroPage(
    {
      head: brand(),
      nowMs: s.nowMs,
      hero: {
        image: heroImage(name, name === 'rookie' ? 'idle' : 'happy', 'bright', built),
        label: built ? (s.hired?.name ?? '') : copy.characters[name],
      },
    },
    {
      blocks: [
        lead ?? { name: 'title', content: phrase, tone: TONE.body, rows: 1 },
        { name: 'lines', content: copy.newAgent.createdHint, tone: TONE.hint, rows: 'fill' },
      ],
    },
  )
}
