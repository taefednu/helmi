// Иконки очков (генерирует tools/icons/make_icons.py). Подключение к экранам — отдельная задача.
const files = import.meta.glob<string>('../assets/icons/*.png', {
  eager: true,
  query: '?url',
  import: 'default',
})

// Иконки как data-URL (base64): отдаём хосту через updateImageRawData без сетевого запроса.
const inline = import.meta.glob<string>('../assets/icons/*.png', {
  eager: true,
  query: '?inline',
  import: 'default',
})

export const ICON_NAMES = [
  'inbox',
  'errands',
  'clients',
  'pitcher',
  'digest',
  'post',
  'calendar',
  'star',
  'generic',
] as const
export const ICON_SIZES = [64, 20] as const
export const ICON_BRIGHTNESS = ['bright', 'dim'] as const

export type IconName = (typeof ICON_NAMES)[number]
export type IconSize = (typeof ICON_SIZES)[number]
export type IconBrightness = (typeof ICON_BRIGHTNESS)[number]

export function iconUrl(name: IconName, size: IconSize, brightness: IconBrightness): string {
  const url = files[`../assets/icons/${name}-${size}-${brightness}.png`]
  if (url === undefined) throw new Error(`icon missing: ${name}-${size}-${brightness}`)
  return url
}

/** base64 PNG иконки для `ImageRawDataUpdate.imageData`; размер — ширина контейнера (20 или 64). */
export function iconData(name: IconName, brightness: IconBrightness, size: IconSize = 20): string {
  const url = inline[`../assets/icons/${name}-${size}-${brightness}.png`]
  if (url === undefined) throw new Error(`icon missing: ${name}-${size}-${brightness}`)
  return url.replace(/^data:[^,]*,/, '')
}
