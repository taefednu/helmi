import { copy } from '../../copy'
import type { CharacterKey, CharacterRef } from '../characters'
import type { IconBrightness, IconName } from '../icons'

/** Текстовый контейнер страницы. Координаты и ID живут только в ui/screens/. */
export interface ContainerSpec {
  id: number
  name: string
  x: number
  y: number
  w: number
  h: number
  content: string
  /** Ровно один на странице: он ловит ввод. */
  capture: boolean
  /** textColor 0..4 (SDK 0.0.14+). */
  brightness: number
  padding: number
  borderWidth?: number
  borderRadius?: number
}

/** Картинка-контейнер (иконка 20×20 и т. п.): данные хост получает отдельным вызовом после create/rebuild. */
export interface ImageSpec {
  id: number
  name: string
  x: number
  y: number
  w: number
  h: number
  /** Иконка 20×20 / 64×64 или персонаж; ровно одно из двух. */
  icon?: IconName
  /** Персонаж из набора очков; вместе с `built` — запасной, если PNG сборного аватара не пришёл. */
  character?: CharacterRef
  /** Сборный аватар (F31b): PNG отдаёт бэкенд по этим деталям. */
  built?: Record<string, string | number>
  tone: IconBrightness
}

export interface PageSpec {
  containers: ContainerSpec[]
  /** ≤ 4 (SDK). Нет = без картинок. */
  images?: ImageSpec[]
  /** Передавать ли контекстное меню (его нужно слать заново при каждом rebuild). */
  menu: boolean
}

export const CANVAS = { w: 576, h: 288 } as const

/** Общая рамка для экранов из одного контейнера `main` (LISTENING, THINKING, DONE, FAILED, OFFLINE, PAIRING). */
export const MAIN = { x: 0, y: 40, w: CANVAS.w, h: 208 } as const

/** Склейка строк экрана: пустая строка в аргументах = пустая строка на экране, `false` пропускается. */
export const join = (...parts: (string | false)[]): string =>
  parts.filter((p): p is string => p !== false).join('\n')

/** Одиночный контейнер `main`, он же ловит ввод. */
export function mainPage(content: string, brightness = 4): PageSpec {
  return {
    menu: false,
    containers: [{ id: 1, name: 'main', ...MAIN, content, capture: true, brightness, padding: 8 }],
  }
}

/** Персонаж 128×128 слева (ux-v3 §1): картинка в x=12, y=12, под ней имя; весь текст и меню правее, в колонке COL. */
export const HERO = { x: 12, y: 12, size: 128 } as const
export const COL = { x: 156, w: 408 } as const

export function heroImage(
  name: CharacterKey,
  frame: CharacterRef['frame'] = 'idle',
  tone: IconBrightness = 'bright',
  built?: Record<string, string | number>,
  size: 64 | 128 = HERO.size,
): ImageSpec {
  return {
    id: 30,
    name: 'char',
    x: HERO.x,
    y: HERO.y,
    w: size,
    h: size,
    character: { name, frame, size },
    ...(built && { built }),
    tone,
  }
}

/** Подпись имени персонажа под картинкой (единственный текст левее колонки). */
export function heroLabel(label: string): ContainerSpec {
  return {
    id: 9,
    name: 'cname',
    x: 8,
    y: HERO.y + HERO.size + 4,
    w: 144,
    h: 30,
    content: label,
    capture: false,
    brightness: 2,
    padding: 1,
  }
}

/**
 * Меню действий внизу колонки (ux-v3 §0.3): выбранный пункт в рамке и ярко (`sel`, ловит ввод), следующие два
 * тусклой строкой (`rest`). Рамка у контейнера постоянна, SDK не меняет её в textContainerUpgrade; смена выбора —
 * перестановка текстов по кругу, раскладка и картинка не трогаются.
 */
export function menuRow(items: string[], at: number, y = 244): ContainerSpec[] {
  const first = Math.min(at, items.length - 1)
  const rest = [1, 2]
    .map((k) => items[(first + k) % items.length])
    .filter((_, k) => k < items.length - 1)
  const box = { y, h: 40, padding: 6 } as const
  return [
    {
      ...box,
      id: 20,
      name: 'sel',
      x: COL.x,
      w: 200,
      content: copy.card.pick(items[first] ?? ''),
      capture: true,
      brightness: 4,
      borderWidth: 1,
      borderRadius: 6,
    },
    {
      ...box,
      id: 21,
      name: 'rest',
      x: COL.x + 208,
      w: COL.w - 208,
      content: rest.join(copy.card.gap),
      capture: false,
      brightness: 1,
    },
  ]
}

/**
 * Меню действий столбиком (S7): выбранный пункт в рамке на всю ширину колонки, остальные тусклой строкой под ним.
 * Те же контейнеры `sel`/`rest`, та же перестановка текстов при выборе.
 */
export function menuStack(items: string[], at: number, y = 196): ContainerSpec[] {
  return menuRow(items, at, y).map((c) =>
    c.name === 'sel' ? { ...c, w: COL.w } : { ...c, x: COL.x, y: y + 44, w: COL.w },
  )
}
