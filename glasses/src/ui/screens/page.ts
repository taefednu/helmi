import type { CharacterRef } from '../characters'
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
  character?: CharacterRef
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
