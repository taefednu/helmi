import { copy } from '../../copy'
import { textPx } from '../../lib/budget'
import { fitContainer } from '../fit'
import type { CharacterKey, CharacterRef } from '../characters'
import type { IconBrightness, IconName } from '../icons'
import { bigTextSupported, type BigText } from '../../lib/bigtext'
import type { FrameModel } from '../../lib/frame'
import type { RowModel } from '../../lib/rowframe'
import { glyphData, type GlyphName, type GlyphSize } from '../glyphs'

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
  /** Мелкий глиф 20×20 / 32×32 (ui/glyphs.ts). */
  glyph?: GlyphName
  /** Крупный текст, нарисованный canvas при отправке (lib/bigtext.ts); `tone` задаёт яркость. */
  bigText?: BigText
  /** Тайл общего кадра 576×288 (lib/frame.ts, S11'-img): `tile` — левый верхний угол тайла в кадре. Тайлы лежат и под меню: низ кадра чёрный. */
  frame?: FrameModel
  /** Тайл ряда колонок главного (lib/rowframe.ts): кадр общий для тайлов ряда. */
  row?: RowModel
  tile?: { x: number; y: number }
  tone: IconBrightness
}

export interface PageSpec {
  containers: ContainerSpec[]
  /** ≤ 4 (SDK). Нет = без картинок. */
  images?: ImageSpec[]
  /** Передавать ли контекстное меню (его нужно слать заново при каждом rebuild). */
  menu: boolean
}

/**
 * Уровни яркости textColor 0..4 (SDK 0.0.14+): единственное место, где живут числа. Шрифт один, размера и жирного нет,
 * иерархию дают только эти уровни, рамка выбранного и верхний регистр шапки.
 */
export const TONE = {
  /** Подсказки, сноски, «перевод с …», время, правая часть меню. */
  hint: 1,
  /** Шапка, «сделано», подпись под персонажем. */
  dim: 2,
  /** Черновик ответа, шаги, дела «в работе». */
  draft: 3,
  /** Основной текст. */
  body: 4,
  /** Шапка. */
  head: 2,
  /** Невыбранные пункты меню (3: на сером 2 их почти не видно). */
  rest: 3,
  /** Выбранный пункт (и рамка). */
  sel: 4,
} as const
/** Пробел (литерал с пробелом в экранах запрещён линтером копирайта). */
export const SPACE = String.fromCharCode(32)

export const CANVAS = { w: 576, h: 288 } as const

/** Общая рамка для экранов из одного контейнера `main` (LISTENING, THINKING, DONE, FAILED, OFFLINE, PAIRING). */
export const MAIN = { x: 0, y: 40, w: CANVAS.w, h: 208 } as const

/** Склейка строк экрана: пустая строка в аргументах = пустая строка на экране, `false` пропускается. */
export const join = (...parts: (string | false)[]): string =>
  parts.filter((p): p is string => p !== false).join('\n')

/** Одиночный контейнер `main`, он же ловит ввод. */
export function mainPage(content: string, brightness: number = TONE.body): PageSpec {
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
    brightness: TONE.dim,
    padding: 1,
  }
}

/**
 * Разделитель шапки и тела: отдельный тусклый контейнер из знаков `━` на всю ширину. Выше 30 px строка не
 * прокручивается (27 px + поля), поэтому ставим его только там, где есть 30 px по вертикали.
 */
export function rule(id: number, y: number, x = 0, w: number = CANVAS.w): ContainerSpec {
  const n = Math.floor((w - 2) / textPx(copy.rule))
  return {
    id,
    name: 'rule',
    x,
    y,
    w,
    h: 30,
    content: copy.rule.repeat(n),
    capture: false,
    brightness: TONE.hint,
    padding: 1,
  }
}

/**
 * Глиф на месте: картинка, если PNG уже есть, иначе текстовый знак из copy.glyph (его экран ставит в свой текст).
 * Картинка-глиф занимает один из 4 слотов картинок страницы.
 */
export function glyphSlot(
  id: number,
  name: GlyphName,
  at: { x: number; y: number },
  size: GlyphSize = 20,
  tone: IconBrightness = 'bright',
): { image: ImageSpec } | { text: string } {
  return glyphData(name, size, tone) === null
    ? { text: copy.glyph[name] }
    : { image: { id, name: 'glyph' + id, ...at, w: size, h: size, glyph: name, tone } }
}

/**
 * Глиф в начале строки: картинка слева (текст сдвигается на `shift`) или, пока PNG нет, текстовый знак перед текстом.
 * Знак, который глиф заменяет, из текста экрана убирают: двойного знака быть не должно.
 */
export function glyphLead(
  id: number,
  name: GlyphName,
  at: { x: number; y: number },
  tone: IconBrightness = 'bright',
): { images: ImageSpec[]; lead: string; shift: number } {
  const g = glyphSlot(id, name, at, 20, tone)
  return 'image' in g
    ? { images: [g.image], lead: '', shift: 24 }
    : { images: [], lead: g.text.padEnd(g.text.length + 1), shift: 0 }
}

/** Контейнер-картинка с крупным текстом (≤ 288×144, SDK ImageContainerProperty). */
export const BIG_MAX = { w: 288, h: 144 } as const

/**
 * Крупный текст: картинка, если у плагина есть canvas, иначе тот же текст обычным контейнером `fallback`
 * (экран не ломается). Контейнер-запасной берёт яркость и рамку у вызывающего.
 */
export function bigText(
  big: { id: number; name: string; x: number; y: number; w: number; h: number } & BigText,
  tone: IconBrightness,
  fallback: ContainerSpec,
): { image: ImageSpec } | { container: ContainerSpec } {
  if (!bigTextSupported()) return { container: fallback }
  const { content, px, ...box } = big
  return {
    image: {
      ...box,
      w: Math.min(box.w, BIG_MAX.w),
      h: Math.min(box.h, BIG_MAX.h),
      bigText: { content, px },
      tone,
    },
  }
}

/** Ширина текста шрифтом очков, px (реальный замер, не оценка). */
export { textPx }

/** Поля контейнеров меню: внутри остаётся ≥ 30 px под строку (27 px + 3), иначе симулятор рисует полосу прокрутки,
 *  а первый свайп уходит в неё, а не в приложение. */
export const MENU_PAD = 3
/** Рамка выбранного пункта: 2 px (Илиан 27.11: «жирнее»), поле внутри на столько же меньше — текст на тех же 4 px. */
export const SEL_BORDER = 2
/** Зазор между рамкой выбранного и остальными пунктами; не влезает строка — узкий. */
const MENU_GAP = { wide: 16, narrow: 4 } as const

/**
 * Меню действий внизу (ux-v3 §0.3): выбранный пункт в рамке и ярко (`sel`, ловит ввод), справа от него все остальные
 * одной тусклой строкой (`rest`, по кругу от выбранного). Ширина рамки по самому длинному пункту, чтобы выбор менял
 * только тексты. Если при такой рамке остальные не влезают в строку, рамка по тексту выбранного (раскладка
 * перестраивается). Строка всегда одна, без прокрутки: ширины проверяет тест.
 */
export function menuRow(
  items: string[],
  at: number,
  y = 244,
  x: number = COL.x,
  right: number = COL.x + COL.w,
  gap: string = copy.card.gap,
): ContainerSpec[] {
  const first = Math.min(at, items.length - 1)
  const before = items.slice(0, first).join(gap)
  const after = items.slice(first + 1).join(gap)
  const textW = (t: string): number =>
    t === '' ? 0 : Math.ceil(textPx(t)) + 2 * (MENU_PAD + 1) + 2
  const selW = Math.min(
    right - x,
    Math.ceil(textPx(copy.card.pick(items[first] ?? ''))) + 2 * MENU_PAD + 8,
  )
  const fits = (g: number): boolean =>
    textW(before) + selW + textW(after) + (before === '' ? 0 : g) + (after === '' ? 0 : g) <=
    right - x
  const g = fits(MENU_GAP.wide) ? MENU_GAP.wide : MENU_GAP.narrow
  const box = { y, h: 40, padding: MENU_PAD } as const
  // Порядок пунктов не меняется: слева от рамки те, что раньше в списке, справа — те, что позже.
  const preW = textW(before)
  const selX = x + (before === '' ? 0 : preW + g)
  const restX = selX + selW + g
  const out: ContainerSpec[] = []
  if (before !== '')
    out.push({
      ...box,
      id: 22,
      name: 'pre',
      x,
      w: preW,
      content: before,
      capture: false,
      brightness: TONE.rest,
      padding: MENU_PAD + 1,
    })
  out.push({
    ...box,
    id: 20,
    name: 'sel',
    x: selX,
    w: selW,
    content: copy.card.pick(items[first] ?? ''),
    capture: true,
    brightness: TONE.sel,
    borderWidth: SEL_BORDER,
    padding: MENU_PAD + 1 - SEL_BORDER,
    borderRadius: 6,
  })
  if (after !== '')
    out.push({
      ...box,
      id: 21,
      name: 'rest',
      x: restX,
      w: right - restX,
      content: after,
      capture: false,
      brightness: TONE.rest,
      padding: MENU_PAD + 1, // у выбранного рамка 2 + поле 2: текст на тех же 4 px
    })
  return out
}

/**
 * Меню действий столбиком (S7): выбранный пункт в рамке на всю ширину колонки, остальные тусклой строкой под ним.
 * Те же контейнеры `sel`/`rest`, та же перестановка текстов при выборе.
 */
export function menuStack(items: string[], at: number, y = 252): ContainerSpec[] {
  return menuRow(items, at, y).map((c) =>
    c.name === 'sel'
      ? { ...c, x: COL.x, w: COL.w, y: y - 44, h: 40 }
      : fitContainer({ ...c, x: COL.x, w: COL.w, h: 36 }),
  )
}
