import { bigTextSupported } from '../../lib/bigtext'
import { GRID, type Block } from './layout'
import { TONE } from './page'

/**
 * Главная фраза экрана (v4) крупно-жирно картинкой: кадр зависит только от текста, поэтому строится один раз
 * на показ (кэш в render.ts), а всё, что обновляется (шаги, уровень, таймер), остаётся текстом.
 * Нет canvas — undefined, экран отдаёт обычный заголовок.
 */
export const bigLead = (
  content: string,
  px: number,
  opts: { minPx?: number; maxLines?: number; rows?: number } = {},
): Block | undefined =>
  bigTextSupported()
    ? {
        name: 'title',
        content,
        tone: TONE.body,
        // высота под все строки крупным кеглем (межстрочный ≈ 1,15 кегля), иначе вторая строка срезается
        rows: opts.rows ?? Math.max(3, Math.ceil(((opts.maxLines ?? 1) * px * 1.15) / GRID.step)),
        big: { px, minPx: opts.minPx ?? 28, maxLines: opts.maxLines ?? 1 },
      }
    : undefined
