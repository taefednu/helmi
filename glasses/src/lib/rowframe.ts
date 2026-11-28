// Ряд колонок главного (S1') одним кадром: персонажи 96×96 + «плюс» («Новый агент») + «стопка» («Ещё N») рисуются на
// одном canvas и режутся на тайлы ≤ 288 px по две колонки. Так страница держит ≤ 2 картинки ряда + глиф «ждёт».
// Кадр не знает о курсоре и бегущей строке: свайп меняет только текст и ничего не пересылает.
import type { CharacterRef } from '../ui/characters'

/** Колонка ряда: агент (спрайт), «плюс» или «стопка»; `tone` — яркость спрайта агента. */
export type AgentCol = {
  kind: 'agent'
  char: CharacterRef
  /** Собранное лицо (F31b-1): PNG бэкенда вместо героя `char`. */
  built?: Record<string, string | number>
  tone: 'bright' | 'dim'
}
export type RowCol = AgentCol | { kind: 'new' } | { kind: 'more' }

export interface RowModel {
  cols: RowCol[]
}

/** Колонка 134 px, картинка 96 по её центру (сетка v4, layout.ts TILE); тайл — две колонки (≤ 288 px SDK). */
export const ROW = { col: 134, size: 96, tile: 268 } as const
const GAP = (ROW.col - ROW.size) / 2
const LEVEL = 255

export interface Rect {
  x: number
  y: number
  w: number
  h: number
  /** Уровень серого: 255 — залить ярко, 0 — стереть (внутренность карточки). */
  v: number
}

const rect = (x: number, y: number, w: number, h: number, v = LEVEL): Rect => ({ x, y, w, h, v })

/** Жирный пиксельный «+» (шаг клетки 6 px): две перекладины по 18 px. */
const PLUS: Rect[] = [rect(15, 39, 66, 18), rect(39, 15, 18, 66)]

/** Стопка из трёх смещённых контурных карточек с силуэтом на передней: «там ещё агенты», не «плюс». */
const STACK: Rect[] = [0, 1, 2].flatMap((i): Rect[] => {
  const x = 10 + 12 * i
  const y = 8 + 8 * i
  const card = [rect(x, y, 48, 60), rect(x + 4, y + 4, 40, 52, 0)]
  return i < 2 ? card : [...card, rect(x + 15, y + 14, 18, 16), rect(x + 8, y + 34, 32, 14)]
})

/** Фигуры колонки в её квадрате 96×96; null — колонка рисуется спрайтом. */
export const shapesOf = (c: RowCol): Rect[] | null =>
  c.kind === 'new' ? PLUS : c.kind === 'more' ? STACK : null

/** Ширина кадра: колонки подряд. */
export const rowWidth = (m: RowModel): number => ROW.col * m.cols.length

/** Рисует кадр; `png(col)` — base64 спрайта или null (нет файла: колонка остаётся пустой). null — нет canvas. */
export async function renderRow(
  m: RowModel,
  png: (c: AgentCol) => string | null,
): Promise<HTMLCanvasElement | null> {
  if (typeof document === 'undefined' || typeof document.createElement !== 'function') return null
  const canvas = document.createElement('canvas')
  canvas.width = rowWidth(m)
  canvas.height = ROW.size
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.imageSmoothingEnabled = false
  for (const [k, c] of m.cols.entries()) {
    const x0 = ROW.col * k + GAP
    const shapes = shapesOf(c)
    if (shapes) {
      for (const r of shapes) {
        ctx.fillStyle = `rgb(${r.v},${r.v},${r.v})`
        ctx.fillRect(x0 + r.x, r.y, r.w, r.h)
      }
    } else if (c.kind === 'agent') {
      const b64 = png(c)
      if (b64 === null) continue
      const img = await new Promise<HTMLImageElement>((ok, fail) => {
        const i = new Image()
        i.onload = () => ok(i)
        i.onerror = () => fail(new Error('character png'))
        i.src = 'data:image/png;base64,' + b64
      })
      ctx.drawImage(img, x0, 0, ROW.size, ROW.size)
    }
  }
  return canvas
}
