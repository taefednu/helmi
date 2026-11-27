import { measureTextWrap } from '@evenrealities/pretext'
import { fitPx, textPx } from '../lib/budget'
import { wrapLines } from './reply'
import type { ContainerSpec, PageSpec } from './screens'

/** Высота строки шрифта очков, px (прошивка, LVGL). */
export const LINE_PX = 27

/** Место под текст внутри рамки: padding и border съедают его с каждой стороны. */
export function innerOf(c: ContainerSpec): { w: number; h: number } {
  const inset = c.padding + (c.borderWidth ?? 0)
  return { w: c.w - 2 * inset, h: c.h - 2 * inset }
}

/** Текст выше места → симулятор и очки включают прокрутку, а свайп уходит в неё, а не в приложение. */
export function overflows(c: ContainerSpec): boolean {
  const inner = innerOf(c)
  return measureTextWrap(c.content, inner.w).height > inner.h
}

/**
 * Урезать текст контейнера, чтобы он влез без прокрутки. Явные строки (\n) сохраняются: лишние переносы
 * внутри строки режутся «…», чтобы последние строки (счётчики, «скрыто N») остались видны.
 */
export function fitContainer(c: ContainerSpec): ContainerSpec {
  if (!overflows(c)) return c
  const inner = innerOf(c)
  const max = Math.max(1, Math.floor(inner.h / LINE_PX))
  const rows = c.content.split('\n').slice(0, max)
  let spare = max - rows.length
  const out: string[] = []
  for (const row of rows) {
    const wrapped = wrapLines(row, inner.w).map((l) => l.trimEnd())
    const take = Math.min(wrapped.length, 1 + spare)
    spare -= take - 1
    const head = wrapped.slice(0, take - 1)
    const rest = wrapped.slice(take - 1).join(' ')
    out.push(...head, take < wrapped.length ? fitPx(rest, inner.w) : rest)
  }
  let fitted = { ...c, content: out.join('\n') }
  // Перенос прошивки может разойтись с нашим на слово: дорезаем последнюю строку, пока не влезет.
  while (overflows(fitted) && fitted.content !== '') {
    const ls = fitted.content.split('\n')
    const last = ls.pop() ?? ''
    const shorter = fitPx(last, textPx(last) - 8)
    if (shorter !== last && shorter !== '…') ls.push(shorter)
    fitted = { ...fitted, content: ls.join('\n') }
  }
  return fitted
}

/** Общий guard перед SDK: ни один контейнер страницы не уходит с прокруткой. */
export const fitPage = (p: PageSpec): PageSpec => ({
  ...p,
  containers: p.containers.map(fitContainer),
})
