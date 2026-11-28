// Персонажи очков (glasses/src/assets/characters, pixel-artist). Данные — base64 PNG, как у иконок.
const inline = import.meta.glob<string>('../assets/characters/*.png', {
  eager: true,
  query: '?inline',
  import: 'default',
})

export interface CharacterRef {
  /** `postman`, `owl`, … (docs/product/characters.md §3). */
  name: string
  frame: 'idle' | 'sleep' | 'happy'
  size: 64 | 96 | 128
}

export function characterData(c: CharacterRef, tone: 'bright' | 'dim'): string {
  const url = inline[`../assets/characters/${c.name}.${c.frame}.${tone}.${c.size}.png`]
  if (url === undefined)
    throw new Error(`character missing: ${c.name}.${c.frame}.${tone}.${c.size}`)
  return url.replace(/^data:[^,]*,/, '')
}

export const CHARACTER_KEYS = [
  'postman',
  'negotiator',
  'seller',
  'owl',
  'scout',
  'rookie',
  'secretary',
  'archivist',
] as const
export type CharacterKey = (typeof CHARACTER_KEYS)[number]

const BY_ICON: Record<string, CharacterKey> = {
  clients: 'seller',
  pitcher: 'scout',
  digest: 'owl',
  calendar: 'secretary',
}

/** Персонаж агента (characters.md §3): базовые — по id, остальные — по icon_key; иначе «Новенький». */
export function characterOf(tile: {
  id: string
  icon_key: string
  character?: string | undefined
}): CharacterKey {
  const own = CHARACTER_KEYS.find((c) => c === tile.character)
  if (own !== undefined) return own
  if (tile.id === 'inbox') return 'postman'
  if (tile.id === 'errands') return 'negotiator'
  return BY_ICON[tile.icon_key] ?? 'rookie'
}

/** Детали собранного лица плитки (F31b-1); нет — агент в герое. Персонаж и лицо читаются из одной плитки. */
export function builtOf(tile: {
  avatar?:
    { kind: 'hero' | 'built'; parts?: Record<string, string | number> | undefined } | undefined
}): Record<string, string | number> | undefined {
  return tile.avatar?.kind === 'built' ? tile.avatar.parts : undefined
}

/** Аватар агента из `persona.avatar`: герой — локальный персонаж; собранный — детали для PNG бэкенда + запасной rookie. */
export interface Avatar {
  character: CharacterKey
  built?: Record<string, string | number>
}

export function avatarOf(
  p:
    | {
        avatar: {
          kind: 'hero' | 'built'
          key?: string | null | undefined
          parts?: Record<string, string | number> | undefined
        }
      }
    | undefined,
): Avatar {
  if (p?.avatar.kind === 'built' && p.avatar.parts)
    return { character: 'rookie', built: p.avatar.parts }
  return { character: heroCharacter(p?.avatar.key ?? null) }
}

/** Персонаж для тоста найма: герой из `persona.avatar.key`, если он есть среди наших (характер ≠ rookie); иначе «Новенький». */
export function heroCharacter(hero: string | null): CharacterKey {
  const k = CHARACTER_KEYS.find((c) => c === hero)
  return k !== undefined && k !== 'rookie' ? k : 'rookie'
}
