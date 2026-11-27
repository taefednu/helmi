// Крупный текст картинкой: шрифт очков один и без размеров, поэтому три места (пробный прогон найма, лимит,
// «скрыл N» во Входящих) рисуем в canvas WebView и отдаём хосту как PNG. Без canvas (vitest/node) экран
// собирается обычным текстовым контейнером: страница выбирает сама через `bigTextSupported()`.

/** Серый уровень белого: как у PNG персонажей (bright = 255, dim = середина шкалы). */
export const BIG_LEVEL = { bright: 255, dim: 115 } as const

/** Межстрочный коэффициент и фон: чёрный = прозрачный на очках. */
const LEADING = 1.15

/** Семейство CSS-шрифта (системный без засечек). */
const FAMILY = 'sans-serif'

export interface BigText {
  content: string
  /** Кегль, px. */
  px: number
  /** Заголовок над текстом: жирный, кегль ×1.7 (эксперимент S11 из картинок). */
  head?: string
}

/** Поле слева и справа внутри картинки. */
const PAD = 6
const headPx = (px: number): number => Math.round(px * 1.7)

let override: boolean | undefined
/** Тест подменяет наличие canvas; `undefined` — по окружению. */
export const setBigTextSupport = (v: boolean | undefined): void => {
  override = v
}

/** Есть ли у плагина canvas (в WebView очков и симуляторе — есть, в vitest/node — нет). */
export const bigTextSupported = (): boolean =>
  override ?? (typeof document !== 'undefined' && typeof document.createElement === 'function')

/** Перенос по словам под ширину `maxW` (измеритель передаётся: canvas в WebView, подстановка в тесте). */
export function wrapWords(text: string, maxW: number, width: (s: string) => number): string[] {
  const out: string[] = []
  let line = ''
  for (const word of text.split(/\s+/).filter((w) => w !== '')) {
    const next = line === '' ? word : `${line} ${word}`
    if (line !== '' && width(next) > maxW) {
      out.push(line)
      line = word
    } else line = next
  }
  if (line !== '') out.push(line)
  return out
}

/** Высота блока из n строк кегля px. */
export const blockHeight = (n: number, px: number): number => Math.ceil(n * px * LEADING)

/**
 * Рисует текст на чёрном без сглаживания: после fillText каждый пиксель режется порогом в 0 или в уровень тона,
 * иначе серое месиво из антиалиасинга на 4-битном дисплее. Возвращает base64 PNG без префикса data-URL; null — нет canvas.
 */
export function renderBigText(
  t: BigText,
  w: number,
  h: number,
  tone: keyof typeof BIG_LEVEL,
): string | null {
  if (!bigTextSupported()) return null
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = '#fff'
  ctx.textBaseline = 'top'
  // Кегль уменьшаем, пока текст не войдёт в высоту: обрезанная фраза хуже мелкой.
  let px = t.px
  let rows: string[] = []
  let headH = 0
  for (; px >= 12; px -= 2) {
    ctx.font = px + 'px ' + FAMILY
    rows = wrapWords(t.content, w - 2 * PAD, (s) => ctx.measureText(s).width)
    headH = t.head ? blockHeight(1, headPx(px)) : 0
    if (headH + blockHeight(rows.length, px) <= h) break
  }
  if (t.head) {
    ctx.font = 'bold ' + headPx(px) + 'px ' + FAMILY
    ctx.fillText(t.head, PAD, 0)
  }
  ctx.font = px + 'px ' + FAMILY
  rows.forEach((row, k) => ctx.fillText(row, PAD, headH + Math.round(k * px * LEADING)))
  const img = ctx.getImageData(0, 0, w, h)
  const level = BIG_LEVEL[tone]
  for (let i = 0; i < img.data.length; i += 4) {
    const v = (img.data[i] ?? 0) >= 128 ? level : 0
    img.data[i] = img.data[i + 1] = img.data[i + 2] = v
    img.data[i + 3] = 255
  }
  ctx.putImageData(img, 0, 0)
  return canvas.toDataURL('image/png').replace(/^data:[^,]*,/, '')
}
