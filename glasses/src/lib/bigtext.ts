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
  /**
   * Широкий жирный текст, разрезанный на тайлы ≤ 288 px (S2' карточка): каждый тайл переносит по всей ширине `wrap.w`
   * и рисует свою часть (`dx` — левый край тайла в строке). Кегль идёт вниз от `px` до `minPx`, дальше строки
   * режутся «…» по `maxLines`.
   */
  wrap?: { w: number; dx: number }
  minPx?: number
  maxLines?: number
  /** Галочка слева от текста (S3 «Готово»): рисуется путём на canvas, текст сдвигается правее. */
  check?: boolean
  /** S6' пустые Входящие: `content` — число (жирное, `px`), справа подпись (18, ярко) и под ней мелкая строка (14, тусклее). */
  stat?: { caption: string; sub: string }
}

/** Кегль крупного текста входящего (S2'): от `px` вниз до `minPx`, дальше «…» (reply.ts, screens/card.ts). */
export const CARD_BIG = { px: 26, minPx: 22 } as const

/** Поле слева у широкого текста: те же 4 px, что у текстовых контейнеров сетки. */
const WRAP_PAD = 4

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

/** Режет по слову с «…», пока строка не влезет. */
function ellipsize(text: string, maxW: number, width: (s: string) => number): string {
  const words = text.split(' ')
  while (words.length > 1 && width(words.join(' ') + '…') > maxW) words.pop()
  let s = words.join(' ')
  while (s.length > 1 && width(s + '…') > maxW) s = s.slice(0, -1)
  return s + '…'
}

/**
 * Жирный текст в `maxLines` строк: кегль падает от `px` до `minPx`, пока не влезет; на минимуме хвост режется «…».
 * `cut` — текст не влез целиком (полный остаётся в «Показать целиком»). Чистая: ширину даёт измеритель.
 */
export function fitRows(
  text: string,
  maxW: number,
  px: number,
  minPx: number,
  maxLines: number,
  width: (s: string, px: number) => number,
): { px: number; rows: string[]; cut: boolean } {
  for (let size = px; ; size -= 2) {
    const rows = wrapWords(text, maxW, (s) => width(s, size))
    if (rows.length <= maxLines) return { px: size, rows, cut: false }
    if (size - 2 < minPx) {
      const head = rows.slice(0, maxLines - 1)
      const tail = ellipsize(rows.slice(maxLines - 1).join(' '), maxW, (s) => width(s, size))
      return { px: size, rows: [...head, tail], cut: true }
    }
  }
}

/** Ширина жирного текста для расчётов вне отрисовки (canvas есть — точно, нет — оценка по числу знаков). */
let probe: CanvasRenderingContext2D | null | undefined
export function boldWidth(s: string, px: number): number {
  if (probe === undefined)
    probe =
      typeof document !== 'undefined' && typeof document.createElement === 'function'
        ? document.createElement('canvas').getContext('2d')
        : null
  if (!probe) return s.length * px * 0.6
  probe.font = `bold ${px}px ${FAMILY}`
  return probe.measureText(s).width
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
  if (t.wrap && t.stat) return renderStat(t, t.stat, t.wrap, w, h, tone, canvas, ctx)
  if (t.wrap) {
    ctx.fillStyle = '#000'
    ctx.fillRect(0, 0, w, h)
    ctx.fillStyle = '#fff'
    ctx.textBaseline = 'top'
    const lead = t.check ? Math.round(t.px * 1.2) : 0
    const fit = fitRows(
      t.content,
      t.wrap.w - 2 * WRAP_PAD - lead,
      t.px,
      t.minPx ?? t.px,
      t.maxLines ?? 3,
      (s, size) => {
        ctx.font = `bold ${size}px ${FAMILY}`
        return ctx.measureText(s).width
      },
    )
    ctx.font = `bold ${fit.px}px ${FAMILY}`
    const dx = t.wrap.dx
    fit.rows.forEach((row, k) =>
      ctx.fillText(row, WRAP_PAD + lead - dx, Math.round(k * fit.px * LEADING)),
    )
    if (t.check) {
      const u = fit.px
      ctx.strokeStyle = '#fff'
      ctx.lineWidth = Math.max(3, Math.round(u * 0.14))
      ctx.lineCap = 'square'
      ctx.beginPath()
      ctx.moveTo(WRAP_PAD - dx + u * 0.05, u * 0.62)
      ctx.lineTo(WRAP_PAD - dx + u * 0.38, u * 0.95)
      ctx.lineTo(WRAP_PAD - dx + u * 1.05, u * 0.2)
      ctx.stroke()
    }
    return threshold(canvas, ctx, w, h, tone)
  }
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
  return threshold(canvas, ctx, w, h, tone)
}

/** Число + подпись + мелкая строка (два тона: яркий слой и тусклый, склеены по максимуму). Тайл рисует свою часть кадра. */
function renderStat(
  t: BigText,
  stat: NonNullable<BigText['stat']>,
  wrap: NonNullable<BigText['wrap']>,
  w: number,
  h: number,
  tone: keyof typeof BIG_LEVEL,
  canvas: HTMLCanvasElement,
  ctx: CanvasRenderingContext2D,
): string {
  const layer = (draw: (c: CanvasRenderingContext2D) => void, level: number): Uint8ClampedArray => {
    const c = document.createElement('canvas')
    c.width = w
    c.height = h
    const x = c.getContext('2d', { willReadFrequently: true })
    if (!x) return new Uint8ClampedArray(w * h * 4)
    x.fillStyle = '#000'
    x.fillRect(0, 0, w, h)
    x.fillStyle = '#fff'
    x.textBaseline = 'top'
    draw(x)
    const d = x.getImageData(0, 0, w, h).data
    for (let i = 0; i < d.length; i += 4) d[i] = (d[i] ?? 0) >= 128 ? level : 0
    return d
  }
  const gap = 12
  const left = WRAP_PAD - wrap.dx
  const measure = (c: CanvasRenderingContext2D, s: string, px: number, bold: boolean): number => {
    c.font = `${bold ? 'bold ' : ''}${px}px ${FAMILY}`
    return c.measureText(s).width
  }
  const numW = measure(ctx, t.content, t.px, true)
  const right = WRAP_PAD + numW + gap
  // подписи сужаются, пока не влезут до края колонки
  const fitPx = (s: string, px: number): number => {
    while (px > 12 && right + measure(ctx, s, px, false) > wrap.w - WRAP_PAD) px -= 1
    return px
  }
  const capPx = fitPx(stat.caption, 18)
  const subPx = fitPx(stat.sub, 14)
  const top = Math.round((h - t.px * LEADING) / 2)
  const bright = layer((c) => {
    c.font = `bold ${t.px}px ${FAMILY}`
    c.fillText(t.content, left, top)
    c.font = `${capPx}px ${FAMILY}`
    c.fillText(stat.caption, right - wrap.dx, top + 6)
  }, BIG_LEVEL[tone])
  const dim = layer((c) => {
    c.font = `${subPx}px ${FAMILY}`
    c.fillText(stat.sub, right - wrap.dx, top + 6 + Math.round(capPx * LEADING) + 4)
  }, BIG_LEVEL.dim)
  const img = ctx.createImageData(w, h)
  for (let i = 0; i < img.data.length; i += 4) {
    const v = Math.max(bright[i] ?? 0, dim[i] ?? 0)
    img.data[i] = img.data[i + 1] = img.data[i + 2] = v
    img.data[i + 3] = 255
  }
  ctx.putImageData(img, 0, 0)
  return canvas.toDataURL('image/png').replace(/^data:[^,]*,/, '')
}

/** Порог яркости без серого: каждый пиксель — 0 или уровень тона. Возвращает base64 PNG без префикса. */
function threshold(
  canvas: HTMLCanvasElement,
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  tone: keyof typeof BIG_LEVEL,
): string {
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
