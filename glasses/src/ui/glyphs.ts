// Мелкие глифы-картинки (pixel-artist кладёт PNG в src/assets/glyphs/ как `<имя>-<размер>-<bright|dim>.png`,
// размеры 20 и 32). Пока файлов нет, glob даёт пустой объект и экран показывает текстовый знак из copy.glyph.
const inline = import.meta.glob<string>('../assets/glyphs/*.png', {
  eager: true,
  query: '?inline',
  import: 'default',
})

/** «Ждёт тебя», стрелка передачи дел, галочка чека, часы, замок приватности. */
export const GLYPH_NAMES = ['waiting', 'handoff', 'check', 'clock', 'lock'] as const
export type GlyphName = (typeof GLYPH_NAMES)[number]
export type GlyphSize = 20 | 32

/** base64 PNG глифа или null, если файла ещё нет. */
export function glyphData(name: GlyphName, size: GlyphSize, tone: 'bright' | 'dim'): string | null {
  const url = inline[`../assets/glyphs/${name}-${size}-${tone}.png`]
  return url === undefined ? null : url.replace(/^data:[^,]*,/, '')
}
