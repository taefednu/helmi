// S11' с canvas: весь экран «Понял так» — ОДИН кадр 576×288 на canvas, который режется механически
// на 4 тайла 288×144 (предел SDK на картинку). Раскладка (`layoutFrame`) чистая: ширину текста ей даёт измеритель,
// поэтому её проверяет vitest без canvas. Низ кадра (y ≥ FRAME_BOTTOM) остаётся чёрным: там обычное меню найма.
import type { CharacterRef } from '../ui/characters'

export interface FrameModel {
  /** Шапка тусклым, обычным регистром, кеглем HEAD_PX. */
  head: string
  /** «Понял так» крупно. */
  title: string
  /** Знак пункта и сами пункты (пометка «~» уже в тексте). */
  bullet: string
  bullets: string[]
  /** Пробный прогон: цифра крупно и одна подпись справа («из 20 последних — сработал бы»). */
  trial?: { n: string; caption: string }
  /** Причина, почему прогона нет (вместо него, тусклой строкой). */
  reason?: string
  /** Имя агента под персонажем. */
  name: string
  /** Персонаж: PNG 96×96 кладётся в FRAME_CHAR 1:1; `built` — сборный аватар (PNG отдаёт бэкенд). */
  char: { ref: CharacterRef; built?: Record<string, string | number> }
}

/** Что рисуем: текст, позиция левого верхнего угла, кегль, жирность, тон. */
export interface FrameText {
  text: string
  x: number
  y: number
  px: number
  bold: boolean
  tone: 'bright' | 'dim'
}

export const FRAME = { w: 576, h: 288, tile: { w: 288, h: 144 } } as const
/** Ниже этой линии кадр чёрный: меню найма — текстовые контейнеры поверх тайлов. */
export const FRAME_BOTTOM = 244
/** Персонаж 96 по центру левой линии (x 12–140). */
export const FRAME_CHAR = { x: 28, y: 20, size: 96 } as const
/** Сетка v4: текст колонки на x=160 (контейнер 156 + поле 4), до правого края 564. */
const COL_X = 160
const COL_W = 404
const LEFT_W = 140
const LEADING = 1.2
/** Шапка кадра: кегль как у шапок остальных экранов (шрифт очков ≈ 18–20 px), не мельче. */
export const HEAD_PX = 18
/** Цифра прогона: кегль и высота блока цифры с подписью. */
const TRIAL_PX = 48
const TRIAL_H = 52

export type Measure = (text: string, px: number, bold: boolean) => number

/** Перенос по словам под ширину. */
function wrap(text: string, maxW: number, w: (s: string) => number): string[] {
  const out: string[] = []
  let line = ''
  for (const word of text.split(/\s+/).filter((x) => x !== '')) {
    const next = line === '' ? word : `${line} ${word}`
    if (line !== '' && w(next) > maxW) {
      out.push(line)
      line = word
    } else line = next
  }
  if (line !== '') out.push(line)
  return out
}

/** Режет по слову с «…», пока строка не влезет в ширину. */
function ellipsize(text: string, maxW: number, w: (s: string) => number): string {
  if (w(text) <= maxW) return text
  const words = text.split(' ')
  while (words.length > 1 && w(words.join(' ') + '…') > maxW) words.pop()
  let s = words.join(' ')
  while (s.length > 1 && w(s + '…') > maxW) s = s.slice(0, -1)
  return s + '…'
}

/** Не больше `n` строк: хвост последней режется «…». */
function clamp(lines: string[], n: number, maxW: number, w: (s: string) => number): string[] {
  if (lines.length <= n) return lines
  return [...lines.slice(0, n - 1), ellipsize(lines.slice(n - 1).join(' '), maxW, w)]
}

export function layoutFrame(m: FrameModel, measure: Measure): FrameText[] {
  const out: FrameText[] = []
  const put = (
    text: string,
    x: number,
    y: number,
    px: number,
    tone: FrameText['tone'],
    bold = false,
  ): void => {
    out.push({ text, x: Math.round(x), y: Math.round(y), px, bold, tone })
  }
  const w =
    (px: number, bold = false) =>
    (s: string) =>
      measure(s, px, bold)

  // Колонка текста, порядок чтения сверху вниз: шапка, «Понял так», пункты, прогон.
  put(ellipsize(m.head, COL_W, w(HEAD_PX)), COL_X, 8, HEAD_PX, 'dim')
  put(ellipsize(m.title, COL_W, w(24, true)), COL_X, 34, 24, 'bright', true)

  const top = 72
  const reserve = m.trial ? TRIAL_H + 8 : m.reason ? 40 : 0
  const area = FRAME_BOTTOM - 4 - reserve - top
  const GAP = 5
  // Кегль уменьшаем, пока пункты не влезут; на минимуме — по одной строке с «…».
  let px = 20
  let rows: string[][] = []
  const lay = (): void => {
    const maxW = COL_W - measure(m.bullet + ' ', px, false)
    rows = m.bullets.map((b) => wrap(b, maxW, w(px)))
  }
  const height = (): number => rows.reduce((a, r) => a + r.length * px * LEADING + GAP, -GAP)
  for (; px >= 12; px -= 1) {
    lay()
    if (height() <= area) break
  }
  if (px < 12) {
    px = 12
    const maxW = COL_W - measure(m.bullet + ' ', px, false)
    rows = m.bullets.map((b) => clamp(wrap(b, maxW, w(px)), 1, maxW, w(px)))
  }
  const bw = measure(m.bullet + ' ', px, false)
  let y = top
  for (const r of rows) {
    put(m.bullet, COL_X, y, px, 'bright')
    r.forEach((line, k) => put(line, COL_X + bw, y + k * px * LEADING, px, 'bright'))
    y += r.length * px * LEADING + GAP
  }

  // Прогон (или причина его отсутствия) — по центру свободной полосы между пунктами и меню, чтобы пустоты не было.
  const centre = (h: number): number => Math.round(y + Math.max(0, (FRAME_BOTTOM - y - h) / 2))
  if (m.trial) {
    const ty = centre(TRIAL_H)
    put(m.trial.n, COL_X, ty, TRIAL_PX, 'bright', true)
    const x = COL_X + measure(m.trial.n, TRIAL_PX, true) + 12
    put(ellipsize(m.trial.caption, COL_X + COL_W - x, w(18)), x, ty + 16, 18, 'bright')
  } else if (m.reason) {
    const lines = clamp(wrap(m.reason, COL_W, w(14)), 2, COL_W, w(14))
    const ry = centre(lines.length * 14 * LEADING)
    lines.forEach((line, k) => put(line, COL_X, ry + k * 14 * LEADING, 14, 'dim'))
  }

  // Левая колонка: имя под персонажем, по центру.
  const cx = FRAME_CHAR.x + FRAME_CHAR.size / 2
  const label = ellipsize(m.name, LEFT_W, w(16))
  put(
    label,
    Math.max(4, cx - measure(label, 16, false) / 2),
    FRAME_CHAR.y + FRAME_CHAR.size + 6,
    16,
    'dim',
  )
  return out
}

const FAMILY = 'sans-serif'
/** Те же уровни серого, что у PNG персонажей и крупного текста (lib/bigtext.ts). */
const LEVEL = { bright: 255, dim: 115 } as const

/** Есть ли чем рисовать кадр (в vitest/node — нет). */
export const frameSupported = (): boolean =>
  typeof document !== 'undefined' && typeof document.createElement === 'function'

const loadImage = (b64: string): Promise<HTMLImageElement> =>
  new Promise((ok, fail) => {
    const img = new Image()
    img.onload = () => ok(img)
    img.onerror = () => fail(new Error('character png'))
    img.src = 'data:image/png;base64,' + b64
  })

const surface = (): [HTMLCanvasElement, CanvasRenderingContext2D] | null => {
  const c = document.createElement('canvas')
  c.width = FRAME.w
  c.height = FRAME.h
  const x = c.getContext('2d', { willReadFrequently: true })
  return x ? [c, x] : null
}

/**
 * Рисует кадр целиком. Текст каждого тона — на своём слое с порогом (без серого месива антиалиасинга на 4-битном
 * дисплее), слои складываются; персонаж ложится сверху без сглаживания. null — нет canvas. Нет PNG персонажа
 * (`charPng === null`) — кадр без него: текст важнее.
 */
export async function renderFrame(
  m: FrameModel,
  charPng: string | null,
): Promise<HTMLCanvasElement | null> {
  if (!frameSupported()) return null
  const main = surface()
  if (!main) return null
  const [canvas, ctx] = main
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, FRAME.w, FRAME.h)
  const font = (px: number, bold: boolean): string => `${bold ? 'bold ' : ''}${px}px ${FAMILY}`
  const texts = layoutFrame(m, (s, px, bold) => {
    ctx.font = font(px, bold)
    return ctx.measureText(s).width
  })
  ctx.globalCompositeOperation = 'lighter'
  for (const tone of ['bright', 'dim'] as const) {
    const layer = surface()
    if (!layer) return null
    const [lc, lx] = layer
    lx.fillStyle = '#000'
    lx.fillRect(0, 0, FRAME.w, FRAME.h)
    lx.fillStyle = '#fff'
    lx.textBaseline = 'top'
    for (const t of texts.filter((x) => x.tone === tone)) {
      lx.font = font(t.px, t.bold)
      lx.fillText(t.text, t.x, t.y)
    }
    const img = lx.getImageData(0, 0, FRAME.w, FRAME.h)
    for (let i = 0; i < img.data.length; i += 4) {
      const v = (img.data[i] ?? 0) >= 128 ? LEVEL[tone] : 0
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v
      img.data[i + 3] = 255
    }
    lx.putImageData(img, 0, 0)
    ctx.drawImage(lc, 0, 0)
  }
  if (charPng !== null) {
    ctx.imageSmoothingEnabled = false
    const { x, y, size } = FRAME_CHAR
    ctx.drawImage(await loadImage(charPng), x, y, size, size)
  }
  return canvas
}

/** Тайл кадра (tx, ty — левый верхний угол) как base64 PNG без префикса. */
export function frameTile(
  full: HTMLCanvasElement,
  tx: number,
  ty: number,
  w: number = FRAME.tile.w,
  h: number = FRAME.tile.h,
): string | null {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  const ctx = c.getContext('2d')
  if (!ctx) return null
  ctx.drawImage(full, -tx, -ty)
  return c.toDataURL('image/png').replace(/^data:[^,]*,/, '')
}
