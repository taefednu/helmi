import { copy } from '../../copy'
import type { AppState } from '../../state/machine'
import { characterOf } from '../characters'
import { bigPhrase, brand, messagePage } from './layout'
import { TONE, glyphSlot } from './page'
import type { ImageSpec, PageSpec } from './page'

/** Два маленьких персонажа 64×64 внутри рамки тоста передачи: кто передал и кому. */
function handoffImages(s: AppState, from: string, to: string): ImageSpec[] {
  const tile = (id: string) =>
    s.agents.find((a) => a.id === id) ?? { id, icon_key: 'generic' as const }
  const chars: ImageSpec[] = [
    [7, 'from', from, 64],
    [8, 'to', to, 148],
  ].map(([id, name, agent, x]) => ({
    id: id as number,
    name: name as string,
    x: x as number,
    y: 110,
    w: 64,
    h: 64,
    character: {
      name: characterOf(tile(agent as string)),
      frame: 'idle' as const,
      size: 64 as const,
    },
    tone: 'bright' as const,
  }))
  // Стрелка передачи в зазоре 128…148 между персонажами (3 картинки на странице).
  const arrow = glyphSlot(40, 'handoff', { x: 128, y: 132 })
  return 'image' in arrow ? [...chars, arrow.image] : chars
}

/** S12: тост по центру в рамке — ««имя» запомнил» (2) и фраза агента (4). Строка ≈ 27 px: при padding 8 в 40-px контейнере симулятор рисует полосу прокрутки. */
export function rememberedScreen(s: AppState): PageSpec {
  const r = s.remembered
  if (!r?.handoff) {
    // Тост «запомнил» на сетке v4: «Запомнил для «имя»» крупно, фраза агента текстом (ловит ввод).
    const title = copy.remembered.title(r?.name ?? '')
    const lead = bigPhrase(title)
    return messagePage(
      { head: brand(), nowMs: s.nowMs },
      { ...(lead ? { lead } : { title }), lines: copy.remembered.what(r?.text ?? '') },
    )
  }
  const box = { w: 448, capture: false, padding: 1 } as const
  const h = r?.handoff
  // С персонажами текст сдвигается правее них (x=228); без них (тост «запомнил») — как раньше.
  const text = h ? { x: 228, w: 288 } : { x: 64, w: 448 }
  return {
    menu: false,
    ...(h && { images: handoffImages(s, h.from, h.to) }),
    containers: [
      {
        id: 1,
        name: 'frame',
        x: 48,
        y: 76,
        w: 480,
        h: 136,
        content: '',
        capture: true,
        brightness: TONE.dim,
        padding: 8,
        borderWidth: 2,
        borderRadius: 8,
      },
      {
        ...box,
        id: 2,
        name: 'what',
        ...text,
        y: h ? 90 : 96,
        h: h ? 32 : 40,
        content: r?.handoff ? copy.handoff.title : copy.remembered.title(r?.name ?? ''),
        brightness: TONE.dim,
      },
      {
        ...box,
        id: 3,
        name: 'phrase',
        ...text,
        y: h ? 122 : 140,
        h: h ? 84 : 56,
        content: copy.remembered.what(r?.text ?? ''),
        brightness: TONE.body,
      },
    ],
  }
}
