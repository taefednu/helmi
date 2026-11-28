import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { builtOf, characterOf } from '../characters'
import { tileOf } from './agent'
import { COLS, GRID, bigPhrase, brand, messagePage, rowY } from './layout'
import { glyphSlot } from './page'
import type { ImageSpec, PageSpec } from './page'

/** Два маленьких персонажа 64×64 в левой линии (x 12–140) на строках сетки: кто передал и кому, под ними стрелка передачи. */
function handoffImages(s: AppState, from: string, to: string): ImageSpec[] {
  const size = 64
  const y = rowY(1)
  const chars: ImageSpec[] = [from, to].map((agent, k) => {
    const built = builtOf(tileOf(s, agent))
    return {
      id: 7 + k,
      name: k === 0 ? 'from' : 'to',
      x: COLS.full.x + size * k,
      y,
      w: size,
      h: size,
      character: { name: characterOf(tileOf(s, agent)), frame: 'idle' as const, size: 64 as const },
      ...(built && { built }),
      tone: 'bright' as const,
    }
  })
  // Стрелка по центру пары, строкой ниже (3 картинки на странице).
  const arrow = glyphSlot(40, 'handoff', {
    x: COLS.full.x + size - 10,
    y: y + size + GRID.pad,
  })
  return 'image' in arrow ? [...chars, arrow.image] : chars
}

/** S12/S17: тост передачи (две картинки слева, текст в правой линии) и тост «запомнил» на сетке v4. */
export function rememberedScreen(s: AppState): PageSpec {
  const r = s.remembered
  const frame = { head: brand(), nowMs: s.nowMs }
  if (r?.handoff) {
    const p = messagePage(
      { ...frame, side: true },
      { title: copy.handoff.title, lines: copy.remembered.what(r.text) },
    )
    return {
      ...p,
      images: [...handoffImages(s, r.handoff.from, r.handoff.to), ...(p.images ?? [])],
    }
  }
  // Тост «запомнил»: «Запомнил для «имя»» крупно, фраза агента текстом (ловит ввод).
  const title = copy.remembered.title(r?.name ?? '')
  const lead = bigPhrase(title)
  return messagePage(frame, {
    ...(lead ? { lead } : { title }),
    lines: copy.remembered.what(r?.text ?? ''),
  })
}
