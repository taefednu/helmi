import { copy } from '../../copy'
import { bigTextSupported } from '../../lib/bigtext'
import { fitPx, textPx, wrapPx } from '../../lib/budget'
import { marqueeWindow } from '../../lib/marquee'
import { ROW, type RowCol, type RowModel } from '../../lib/rowframe'
import { wrapLines } from '../reply'
import {
  BIG_MAX,
  HERO,
  SPACE,
  TONE,
  bigText,
  glyphLead,
  glyphSlot,
  type ContainerSpec,
  type ImageSpec,
  type PageSpec,
} from './page'
import type { CharacterRef } from '../characters'
import type { GlyphName } from '../glyphs'
import type { IconBrightness } from '../icons'

/**
 * Единая UI-система очков (docs/screens/design-system.md) на жёсткой сетке. Экран выбирает шаблон и отдаёт ему смысл
 * (метка шапки, блоки текста, подсказка); координаты, яркости и отступы ставит только он.
 *   heroPage (A) персонаж слева + колонка · tilesPage (B) плитки · listPage (C) список · messagePage (D) сообщение.
 *
 * Сетка: у всех текстовых контейнеров padding 4 (рамка меню: border 1 + padding 3), поэтому текст всегда начинается на
 * x контейнера + 4. Две линии текста: x = 12 без персонажа и x = 156 рядом с ним (до 564). Строки тела на шаге 27 px:
 * блок из n строк — y = 44 + 27·k, высота 27·n + 8 (соседние блоки перекрываются только полями). Шапка y=4 h=35,
 * низ (меню или подсказка) y=244 h=40 от x=12 на всю ширину.
 */
export const GRID = {
  pad: 4,
  step: 27,
  bodyY: 44,
  /** Строк тела: 7·27 + 8 = 197 → блок кончается на y = 241 < 244 (низ). */
  maxRows: 7,
  head: { y: 4, h: 35 },
  foot: { y: 244, h: 40 },
  /** Сдвиг текста за глифом 20×20 в строке. */
  glyphShift: 24,
} as const

/** Три зоны 576×288 (шапка, тело, низ): границы для тестов раскладки. Тело заканчивается у верха низа. */
export const ZONE = {
  head: { y: 0, h: 40 },
  body: { y: 40, h: 204 },
  foot: { y: 244, h: 40 },
} as const

/** Две линии текста: на всю ширину или правее персонажа 128 (x 12–140). */
export const COLS = {
  full: { x: 12, w: 552 },
  side: { x: 156, w: 408 },
} as const

/** Ширина текста внутри колонки (без полей): бюджет строк списка по реальной ширине, а не по числу знаков. */
export const innerPx = (col: { w: number }): number => col.w - 2 * GRID.pad

/** y контейнера блока, начинающегося с k-й строки тела, и его высота на n строк. */
export const rowY = (k: number): number => GRID.bodyY + GRID.step * k
export const boxH = (n: number): number => GRID.step * n + 2 * GRID.pad

/** Метка шапки у экранов без своего «что это»: имя продукта. */
export const brand = (): string => copy.idle.header(false)

/** Правый край шапки: часы, перед ними сигнал (глиф 20 + число). */
const CLOCK = { x: 496, w: 68 }
const SIGNAL = { glyphX: 424, countX: 448 }

type Col = (typeof COLS)[keyof typeof COLS]

export interface HeroSpec {
  image: ImageSpec
  /** Имя под персонажем. */
  label: string
}

export interface Frame {
  /** Метка шапки («что это»), обычным регистром, уровень 2. */
  head: string
  nowMs: number
  /** Сколько ждут тебя: > 0 — глиф «ждёт» и число справа в шапке, 0 — ничего. */
  signal?: number
  hero?: HeroSpec
  /** Тело в правой линии без героя: слева свои картинки экрана (тост передачи). */
  side?: boolean
  /** Без часов (карточка Входящих: справа возраст и номер). */
  noClock?: boolean
  /** Номер в очереди «1/7» у правого края шапки (вместо часов), уровень 1; пусто — ничего. */
  pos?: string
}

/** Строка у правого края контейнера шириной `w` (пробелами: выравнивания в текстовом контейнере нет). */
export const flushRight = (t: string, w: number): string =>
  SPACE.repeat(Math.max(0, Math.floor((w - 2 * GRID.pad - textPx(t)) / textPx(SPACE)))) + t

/** Ширина метки шапки, когда справа номер «1/7»: до начала правого блока минус зазор. */
export const HEAD_WITH_POS = CLOCK.x - 8 - COLS.side.x

/** Строка по центру колонки; курсор встаёт левее текста, текст остаётся на месте. */
export function centered(text: string, inner: number, marker = ''): string {
  // Курсор не режет имя: не помещается с пробелом — встаёт вплотную, не помещается и так — имя режется «…».
  const mk = marker && textPx(text) + textPx(marker) > inner ? marker.trimEnd() : marker
  const t = fitPx(text, inner - (mk ? textPx(mk) : 0))
  const space = textPx(SPACE)
  const left = Math.max(0, (inner - textPx(t)) / 2)
  const n = Math.max(0, Math.round((left - (mk ? textPx(mk) : 0)) / space))
  return SPACE.repeat(n) + mk + t
}

const text = (
  id: number,
  name: string,
  x: number,
  y: number,
  w: number,
  n: number,
  content: string,
  tone: number,
  capture = false,
): ContainerSpec => ({
  id,
  name,
  x,
  y,
  w,
  h: boxH(n),
  content,
  capture,
  brightness: tone,
  padding: GRID.pad,
})

function header(f: Frame, col: Col): { containers: ContainerSpec[]; images: ImageSpec[] } {
  const need = f.signal ?? 0
  const sig = need > 0 ? glyphSlot(60, 'waiting', { x: SIGNAL.glyphX, y: GRID.head.y + 8 }) : null
  const countX = sig && 'image' in sig ? SIGNAL.countX : SIGNAL.glyphX
  const labelEnd = sig ? SIGNAL.glyphX : CLOCK.x - 8
  const head = (id: number, name: string, x: number, w: number, content: string, tone: number) =>
    ({
      ...text(id, name, x, GRID.head.y, w, 1, content, tone),
      h: GRID.head.h,
    }) satisfies ContainerSpec
  return {
    images: sig && 'image' in sig ? [sig.image] : [],
    containers: [
      head(90, 'hdr', col.x, labelEnd - col.x, f.head, TONE.head),
      // Справа счётчик, а без него — часы: одно правило на всех карточках (аудит 28.11 #9).
      ...(f.noClock && f.pos
        ? [head(91, 'pos', CLOCK.x, CLOCK.w, flushRight(f.pos, CLOCK.w), TONE.hint)]
        : [head(91, 'time', CLOCK.x, CLOCK.w, copy.idle.clock(new Date(f.nowMs)), TONE.hint)]),
      ...(sig
        ? [
            head(
              92,
              'cnt',
              countX,
              CLOCK.x - countX,
              ('text' in sig ? sig.text + SPACE : '') + need,
              TONE.body,
            ),
          ]
        : []),
    ],
  }
}

/** Низ: подсказка (1) от x=12 на всю ширину; меню рисует menuRow в тех же границах. */
export const foot = (
  content: string,
  capture: boolean,
  tone: number = TONE.hint,
  name = 'hint',
): ContainerSpec => ({
  id: 99, // блоки тела берут 93… (до пяти строк списка), ниже подсказки
  name,
  ...COLS.full,
  y: GRID.foot.y,
  h: GRID.foot.h,
  content,
  capture,
  brightness: tone,
  padding: GRID.pad,
})

/** Блок текста тела: имя контейнера, текст, яркость; строки считаются по ширине колонки. */
export interface Block {
  name: string
  content: string
  tone: number
  /** Глиф 20×20 в начале блока, по центру его первой строки; текст сдвигается на 24. */
  glyph?: GlyphName
  /** Сколько строк занять: число, `fill` — до конца тела; по умолчанию — по тексту. */
  rows?: number | 'fill'
  /**
   * Крупно-жирно картинкой (S2' карточка): текст блока рисует canvas и режет на два тайла по половине колонки
   * (предел SDK на картинку 288). Нужны `rows`; без canvas вызывающий не ставит `big` и отдаёт обычный блок.
   */
  big?: {
    px: number
    minPx: number
    maxLines: number
    check?: boolean
    stat?: { caption: string; sub: string }
  }
}

/** Широкий жирный текст колонки: два тайла по половине ширины (≤ 288), раскладка строк одна на оба. */
function bigTiles(
  content: string,
  big: NonNullable<Block['big']>,
  col: Col,
  y: number,
  h: number,
): ImageSpec[] {
  // С галочкой (S3): строка короткая, одна картинка во всю ширину тайла.
  if (big.check)
    return [
      {
        id: 31,
        name: 'big1',
        x: col.x,
        y,
        w: BIG_MAX.w,
        h,
        bigText: { content, ...big, wrap: { w: BIG_MAX.w, dx: 0 } },
        tone: 'bright',
      },
    ]
  const half = col.w / 2
  return [0, 1].map((k): ImageSpec => ({
    id: 31 + k,
    name: 'big' + (k + 1),
    x: col.x + k * half,
    y,
    w: half,
    h,
    bigText: { content, ...big, wrap: { w: col.w, dx: k * half } },
    tone: 'bright',
  }))
}

/**
 * Главная фраза экрана-сообщения (S5, S8, S12, S16) крупно-жирно картинкой, одна строка (кегль 40 → 26, дальше «…»).
 * Только для фраз, что не меняются на свайп и не по секундам. Без canvas — undefined: экран ставит обычный `title`.
 */
export const bigPhrase = (content: string): Block | undefined =>
  bigTextSupported()
    ? {
        name: 'title',
        content,
        tone: TONE.body,
        rows: 2,
        big: { px: 40, minPx: 26, maxLines: 1 },
      }
    : undefined

export interface Body {
  blocks: Block[]
  /** Крупный текст картинкой 288×96 после блоков (S6' пустые Входящие); без canvas — обычный блок. */
  big?: { name: string; content: string; px: number }
  /** Подсказка внизу (1; `hintTone` — если она главное на экране). */
  hint?: string
  hintTone?: number
  /** Своё меню в зоне низа (menuRow): оно же ловит ввод. */
  menu?: ContainerSpec[]
  /** Контекстное меню платформы (SDK), не путать с меню действий. */
  platformMenu?: boolean
}

const linesOf = (content: string, w: number): number =>
  Math.max(
    1,
    content.split('\n').reduce((n, l) => n + wrapLines(l, w - 2 * GRID.pad).length, 0),
  )

/** Шапка + блоки тела + низ: общее ядро шаблонов A, C и D. */
function column(f: Frame, b: Body, col: Col): PageSpec {
  const head = header(f, col)
  const images: ImageSpec[] = []
  const containers: ContainerSpec[] = []
  let k = 0
  let ids = 93
  const capture =
    b.hint !== undefined || b.menu !== undefined
      ? ''
      : (b.blocks.find((x) => x.name === 'lines') ?? b.blocks[0])?.name
  for (const blk of b.blocks) {
    if (blk.big) {
      const n = Math.min(GRID.maxRows - k, typeof blk.rows === 'number' ? blk.rows : 1)
      // После текстового блока его нижнее поле (2·pad) налезало бы на картинку: сдвигаем и укорачиваем её.
      const lift = k > 0 ? 2 * GRID.pad : 0
      images.push(...bigTiles(blk.content, blk.big, col, rowY(k) + lift, GRID.step * n - lift))
      k += n
      continue
    }
    const g = blk.glyph ? glyphLead(40, blk.glyph, { x: col.x + GRID.pad, y: rowY(k) + 7 }) : null
    const shift = g?.shift ?? 0
    const left = GRID.maxRows - k
    const n = Math.max(
      1,
      Math.min(
        left,
        blk.rows === 'fill'
          ? left
          : (blk.rows ?? linesOf((g?.lead ?? '') + blk.content, col.w - shift)),
      ),
    )
    containers.push(
      text(
        ids++,
        blk.name,
        col.x + shift,
        rowY(k),
        col.w - shift,
        n,
        (g?.lead ?? '') + blk.content,
        blk.tone,
        blk.name === capture,
      ),
    )
    images.push(...(g?.images ?? []))
    k += n
  }
  if (b.big) {
    const rows = 4
    const big = bigText(
      {
        id: 31,
        name: b.big.name,
        x: col.x + GRID.pad,
        y: rowY(k) + 2 * GRID.pad, // сразу под полями предыдущего блока
        w: 288,
        h: 96,
        content: b.big.content,
        px: b.big.px,
      },
      'bright',
      text(ids, b.big.name, col.x, rowY(k), col.w, rows, b.big.content, TONE.body),
    )
    if ('image' in big) images.push(big.image)
    else containers.push(big.container)
  }
  if (f.hero) containers.push(heroName(f.hero.label))
  if (b.hint !== undefined) containers.push(foot(b.hint, true, b.hintTone))
  if (b.menu) containers.push(...b.menu)
  // Лимит SDK 8 текстов: часы шапки уступают место телу (аудит #9: часы везде, где они помещаются).
  const crowded = containers.length + head.containers.length > 8
  return {
    menu: b.platformMenu ?? false,
    images: [...(f.hero ? [f.hero.image] : []), ...head.images, ...images],
    containers: [...containers, ...head.containers.filter((c) => !(crowded && c.name === 'time'))],
  }
}

/** Имя под персонажем: по центру колонки 12–140, на строке сетки под картинкой (y = 152). */
export function heroName(label: string): ContainerSpec {
  const inner = HERO.size - 2 * GRID.pad
  return text(9, 'cname', HERO.x, rowY(4), HERO.size, 1, centered(label, inner), TONE.dim)
}

/** A. Герой: персонаж 128 слева, шапка и тело в колонке справа. */
export const heroPage = (f: Frame & { hero: HeroSpec }, b: Body): PageSpec =>
  column(f, b, COLS.side)

/** D. Сообщение: шапка, заголовок (4), детали (3), подсказка; на всю ширину (или с героем, если он задан). */
export const messagePage = (
  f: Frame,
  b: Omit<Body, 'blocks'> & { title?: string; glyph?: GlyphName; lines?: string; lead?: Block },
): PageSpec => {
  const { title, glyph, lines, lead, ...rest } = b
  return column(
    f,
    {
      ...rest,
      blocks: [
        ...(lead ? [lead] : []),
        ...(title === undefined
          ? []
          : [{ name: 'title', content: title, tone: TONE.body, rows: 1, ...(glyph && { glyph }) }]),
        ...(lines === undefined
          ? []
          : [{ name: 'lines', content: lines, tone: TONE.draft, rows: 'fill' as const }]),
      ],
    },
    f.hero || f.side ? COLS.side : COLS.full,
  )
}

/** C. Список: строки одним контейнером (выбранная помечена ▶ в самой строке), подсказка внизу. */
export const listPage = (f: Frame, rows: string[], hint: string, menu = false): PageSpec =>
  column(
    f,
    {
      blocks: [{ name: 'lines', content: rows.join('\n'), tone: TONE.draft, rows: 'fill' }],
      hint,
      platformMenu: menu,
    },
    COLS.full,
  )

// --- B. Плитки ---

/** Имя плитки на строке 5 сетки (y = 179, центр ≈ 196): эталон home.png держит имя под персонажем с воздухом; статус — строкой ниже. */
/** Три колонки с персонажем по 134 от x=12; текстовая последняя («+ Новый агент») берёт остаток до x=564 (150). */
const TILE = { w: 134, image: 96, row: 5 } as const

export interface TileCol {
  /** Персонаж над подписью; нет — колонка только текстовая («Ещё N», «+ Новый агент»). */
  character?: CharacterRef
  /** Собранное лицо агента: вместо героя `character`, если PNG пришёл. */
  built?: Record<string, string | number>
  tone?: IconBrightness
  /** Строки подписи: первая — имя (с курсором), остальные — статус и «скрыто N». */
  lines: string[]
  selected: boolean
  /** Выбранная колонка: статус (lines[1]) бежит, если не влезает; значение — мс с начала бега. */
  runMs?: number
  /** Нужен ты: текст плитки ярче (3), иначе 2. */
  hot: boolean
  /** Вид колонки для ряда-кадра (`TilesFrame.row`): «плюс» или «стопка» вместо спрайта; по умолчанию агент. */
  kind?: 'agent' | 'new' | 'more'
}

export interface TilesFrame extends Frame {
  cols: TileCol[]
  /** Подсказка; `toast` — тихое состояние (серия сообщений) яркой строкой на её месте. */
  hint: string
  toast?: boolean
  hintTone?: number
  /** Ряд колонок одним кадром (lib/rowframe.ts) вместо картинки на колонку: нужен canvas, решает экран. Все колонки по 134. */
  row?: boolean
}

/** B. Плитки: до 4 колонок по 134 px от x=12, персонаж 96 по центру с y=44, имя и статус по центру на строках 5 и 6 сетки (две строки, ниже — подсказка). */
export function tilesPage(f: TilesFrame): PageSpec {
  const head = header(f, COLS.full)
  const images: ImageSpec[] = []
  if (f.row) {
    const model: RowModel = {
      cols: f.cols.map((c): RowCol =>
        c.character
          ? {
              kind: 'agent',
              char: c.character,
              ...(c.built && { built: c.built }),
              tone: c.tone ?? 'dim',
            }
          : { kind: c.kind === 'more' ? 'more' : 'new' },
      ),
    }
    // Тайл = две колонки (≤ 288 px); кадр в ImageSpec один и тот же объект, его рисуют один раз.
    for (let t = 0; t * 2 < f.cols.length; t++)
      images.push({
        id: 1 + t,
        name: 'p' + (t + 1),
        x: COLS.full.x + ROW.tile * t,
        y: GRID.bodyY,
        w: Math.min(ROW.tile, TILE.w * (f.cols.length - 2 * t)),
        h: TILE.image,
        row: model,
        tile: { x: ROW.tile * t, y: 0 },
        tone: 'bright',
      })
  }
  const tiles = f.cols.map((c, k): ContainerSpec => {
    const x = COLS.full.x + TILE.w * k
    const w =
      k === f.cols.length - 1 && !c.character && !f.row ? COLS.full.x + COLS.full.w - x : TILE.w
    const inner = w - 2 * GRID.pad
    if (c.character && !f.row)
      images.push({
        id: 1 + k,
        name: 'p' + (k + 1),
        x: x + (TILE.w - TILE.image) / 2,
        y: GRID.bodyY,
        w: TILE.image,
        h: TILE.image,
        character: c.character,
        ...(c.built && { built: c.built }),
        tone: c.tone ?? 'dim',
      })
    // Подпись без статуса, куда курсор не влезает даже вплотную («Новый агент»): курсор строкой ниже, имя целиком.
    const cursorBelow =
      c.selected &&
      c.lines.length === 1 &&
      textPx(c.lines[0] ?? '') + textPx(copy.idle.cursor.trimEnd()) > inner
    // Колонка агента: имя целиком (до 2 строк по словам), статус в остаток из 3 строк (151–233, выше подсказки);
    // нижняя строка всегда на месте строки 6, обычная плитка (имя и статус по строке) не сдвигается. Число строк
    // и y не зависят от курсора: свайп меняет только текст (без пересборки страницы).
    const agentCol = c.character !== undefined && c.lines.length === 2
    const status = c.lines[1] ?? ''
    const nameLines = agentCol
      ? wrapPx(c.lines[0] ?? '', inner - textPx(copy.idle.cursor.trimEnd()), 2)
      : []
    const fits = textPx(status) <= inner
    const statusLines = agentCol ? wrapPx(status, inner, fits ? 1 : 3 - nameLines.length) : []
    // Статус не влез и в остаток строк: у выбранной колонки он бежит на нижней строке, выше — пустые, чтобы высота не менялась.
    if (
      agentCol &&
      c.selected &&
      c.runMs !== undefined &&
      statusLines.some((l) => !status.includes(l))
    )
      statusLines.splice(
        0,
        statusLines.length,
        ...statusLines.slice(1).map(() => ''),
        marqueeWindow(status, inner, c.runMs),
      )
    const lines = agentCol
      ? [
          ...nameLines.map((l, i) =>
            centered(l, inner, i === 0 && c.selected ? copy.idle.cursor : ''),
          ),
          ...statusLines.map((l) => centered(l, inner)),
        ]
      : c.lines.map((l, i) =>
          centered(l, inner, i === 0 && c.selected && !cursorBelow ? copy.idle.cursor : ''),
        )
    if (cursorBelow) lines.push(centered(copy.idle.cursor.trimEnd(), inner))
    return text(
      7 + k,
      't' + (k + 1),
      x,
      rowY(agentCol ? Math.min(TILE.row, 7 - lines.length) : TILE.row),
      w,
      lines.length,
      lines.join('\n'),
      c.hot ? TONE.draft : TONE.dim,
    )
  })
  return {
    menu: true,
    images: [...images, ...head.images],
    containers: [
      ...head.containers,
      ...tiles,
      foot(
        f.hint,
        true,
        f.toast ? ((f.signal ?? 0) > 0 ? TONE.draft : TONE.body) : f.hintTone,
        f.toast ? 'toast' : 'hint',
      ),
    ],
  }
}
