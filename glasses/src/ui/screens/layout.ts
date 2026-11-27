import { copy } from '../../copy'
import { fitPx, textPx } from '../../lib/budget'
import {
  SPACE,
  TONE,
  caps,
  glyphLead,
  glyphSlot,
  heroLabel,
  type ContainerSpec,
  type ImageSpec,
  type PageSpec,
} from './page'
import type { CharacterRef } from '../characters'
import type { GlyphName } from '../glyphs'
import type { IconBrightness } from '../icons'

/**
 * Единая UI-система очков (docs/screens/design-system.md). Экран выбирает шаблон и отдаёт ему смысл
 * (метка шапки, заголовок, строки, подсказка); координаты, яркости и регистр шапки ставит только он.
 *   heroPage (A) персонаж слева + колонка · tilesPage (B) плитки · listPage (C) список · messagePage (D) сообщение.
 */

/** Метка шапки у экранов без своего «что это»: имя продукта. */
export const brand = (): string => copy.idle.header(false)

/** Три зоны 576×288: шапка, тело, низ (меню или подсказка, не оба). */
export const ZONE = {
  head: { y: 0, h: 36 },
  body: { y: 40, h: 196 },
  foot: { y: 244, h: 40 },
} as const

/** Колонки по x: на всю ширину или правее персонажа 128 (x 12–140). */
export const COLS = {
  full: { x: 12, w: 552 },
  side: { x: 156, w: 408 },
} as const

/** Отступ между блоками тела, px. */
const GAP = 9
const TITLE_H = 36
/** Правый край шапки: часы, перед ними сигнал (глиф 20 + число). */
const CLOCK = { x: 476, w: 88 }
const SIGNAL = { glyphX: 388, glyphY: 8, countX: 412 }

type Col = (typeof COLS)[keyof typeof COLS]

export interface HeroSpec {
  image: ImageSpec
  /** Имя под персонажем. */
  label: string
}

interface Frame {
  /** Метка шапки («что это»); выводится ЗАГЛАВНЫМИ. */
  head: string
  nowMs: number
  /** Сколько ждут тебя: > 0 — глиф «ждёт» и число справа в шапке, 0 — ничего. */
  signal?: number
  /** Мелкая иконка слева от метки (20×20). */
  icon?: ImageSpec
  hero?: HeroSpec
}

const header = (f: Frame, col: Col): { containers: ContainerSpec[]; images: ImageSpec[] } => {
  const shift = f.icon ? 28 : 0
  const need = f.signal ?? 0
  const sig = need > 0 ? glyphSlot(60, 'waiting', { x: SIGNAL.glyphX, y: SIGNAL.glyphY }) : null
  const countX = sig && 'image' in sig ? SIGNAL.countX : SIGNAL.glyphX
  const labelEnd = sig ? SIGNAL.glyphX : CLOCK.x - 8
  const text = (id: number, name: string, x: number, w: number, content: string, tone: number) =>
    ({
      id,
      name,
      x,
      y: ZONE.head.y,
      w,
      h: ZONE.head.h,
      content,
      capture: false,
      brightness: tone,
      padding: 4,
    }) satisfies ContainerSpec
  return {
    images: [
      ...(f.icon ? [{ ...f.icon, x: col.x, y: 8 }] : []),
      ...(sig && 'image' in sig ? [sig.image] : []),
    ],
    containers: [
      text(90, 'hdr', col.x + shift, labelEnd - col.x - shift, caps(f.head), TONE.head),
      text(91, 'time', CLOCK.x, CLOCK.w, copy.idle.clock(new Date(f.nowMs)), TONE.hint),
      ...(sig
        ? [
            text(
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

const foot = (
  text: string,
  capture: boolean,
  tone: number = TONE.hint,
  name = 'hint',
): ContainerSpec => ({
  id: 95,
  name,
  ...COLS.full,
  y: ZONE.foot.y,
  h: ZONE.foot.h,
  content: text,
  capture,
  brightness: tone,
  padding: 4,
})

interface Body {
  /** Заголовок экрана (4), первой строкой тела. */
  title?: string
  /** Глиф слева от заголовка; без PNG — текстовый знак перед заголовком. */
  glyph?: GlyphName
  /** Строки (3). */
  lines?: string
  /** Подсказка внизу (1; `hintTone` — если она главное на экране). */
  hint?: string
  hintTone?: number
  /** Контекстное меню платформы (SDK), не путать с подсказкой. */
  menu?: boolean
}

/** Шапка + заголовок + строки + подсказка: общее ядро шаблонов A, C и D. */
function column(f: Frame, b: Body, col: Col): PageSpec {
  const head = header(f, col)
  const lead =
    b.title !== undefined && b.glyph
      ? glyphLead(40, b.glyph, { x: col.x, y: ZONE.body.y + 8 })
      : null
  const linesY = ZONE.body.y + (b.title === undefined ? 0 : TITLE_H + GAP)
  const capture = b.hint === undefined ? (b.lines === undefined ? 'title' : 'lines') : 'hint'
  // Шапка в конце списка: экран читается с тела (`containers[0]` — заголовок), порядок на раскладку не влияет.
  const containers: ContainerSpec[] = [
    ...(b.title === undefined
      ? []
      : [
          {
            id: 93,
            name: 'title',
            x: col.x + (lead?.shift ?? 0),
            y: ZONE.body.y,
            w: col.w - (lead?.shift ?? 0),
            h: TITLE_H,
            content: (lead?.lead ?? '') + b.title,
            capture: capture === 'title',
            brightness: TONE.body,
            padding: 4,
          },
        ]),
    ...(b.lines === undefined
      ? []
      : [
          {
            id: 94,
            name: 'lines',
            x: col.x,
            y: linesY,
            w: col.w,
            h: ZONE.body.y + ZONE.body.h - linesY,
            content: b.lines,
            capture: capture === 'lines',
            brightness: TONE.draft,
            padding: 4,
          },
        ]),
    ...(f.hero ? [heroLabel(f.hero.label)] : []),
    ...(b.hint === undefined ? [] : [foot(b.hint, true, b.hintTone)]),
    ...head.containers,
  ]
  return {
    menu: b.menu ?? false,
    images: [...(f.hero ? [f.hero.image] : []), ...head.images, ...(lead?.images ?? [])],
    containers,
  }
}

/** A. Герой: персонаж 128 слева, шапка и тело в колонке справа. */
export const heroPage = (f: Frame & { hero: HeroSpec }, b: Body): PageSpec =>
  column(f, b, COLS.side)

/** D. Сообщение: шапка, заголовок (4), детали (3), подсказка; на всю ширину (или с героем, если он задан). */
export const messagePage = (f: Frame, b: Body): PageSpec =>
  column(f, b, f.hero ? COLS.side : COLS.full)

/** C. Список: строки одним контейнером (выбранная помечена ▶ в самой строке), подсказка внизу. */
export const listPage = (f: Frame, rows: string[], hint: string, menu = false): PageSpec =>
  column(f, { lines: rows.join('\n'), hint, menu }, COLS.full)

// --- B. Плитки ---

const TILE = { w: 138, imageSize: 96, imageY: ZONE.body.y, textY: 140, textH: 96, pad: 4 } as const

export interface TileCol {
  /** Персонаж над подписью; нет — колонка только текстовая («Ещё N», «+ Новый агент»). */
  character?: CharacterRef
  tone?: IconBrightness
  /** Строки подписи: первая — имя (с курсором), остальные — статус и «скрыто N». */
  lines: string[]
  selected: boolean
  /** Нужен ты: текст плитки ярче (3), иначе 2. */
  hot: boolean
}

/** Строка по центру колонки; курсор ▶ встаёт левее имени, имя остаётся на месте. */
function centered(text: string, inner: number, marker = ''): string {
  const t = fitPx(text, inner)
  const space = textPx(SPACE)
  const left = Math.max(0, (inner - textPx(t)) / 2)
  const n = Math.max(0, Math.round((left - (marker ? textPx(marker) : 0)) / space))
  return SPACE.repeat(n) + marker + t
}

export interface TilesFrame extends Frame {
  cols: TileCol[]
  /** Подсказка; `toast` — тихое состояние (серия сообщений) яркой строкой на её месте. */
  hint: string
  toast?: boolean
  hintTone?: number
}

/** B. Плитки: до 4 колонок по 138 px, персонаж 96 по центру, подпись по центру, внизу подсказка. */
export function tilesPage(f: TilesFrame): PageSpec {
  const head = header(f, COLS.full)
  const inner = TILE.w - 2 * TILE.pad
  const images: ImageSpec[] = []
  const tiles = f.cols.map((c, k): ContainerSpec => {
    const x = COLS.full.x + TILE.w * k
    if (c.character)
      images.push({
        id: 1 + k,
        name: 'p' + (k + 1),
        x: x + (TILE.w - TILE.imageSize) / 2,
        y: TILE.imageY,
        w: TILE.imageSize,
        h: TILE.imageSize,
        character: c.character,
        tone: c.tone ?? 'dim',
      })
    return {
      id: 7 + k,
      name: 't' + (k + 1),
      x,
      y: TILE.textY,
      w: TILE.w,
      h: TILE.textH,
      content: c.lines
        .map((l, i) => centered(l, inner, i === 0 && c.selected ? copy.idle.cursor : ''))
        .join('\n'),
      capture: false,
      brightness: c.hot ? TONE.draft : TONE.dim,
      padding: TILE.pad,
    }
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
