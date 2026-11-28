import { builtOf, characterOf } from '../characters'
import { needYouTotal, tileRows, type AppState } from '../../state/machine'
import { copy } from '../../copy'
import { bigTextSupported } from '../../lib/bigtext'
import { tilesPage, type TileCol } from './layout'
import type { PageSpec } from './page'

/**
 * Главный экран Helmi (S1', шаблон B «Плитки»): шапка «Helmi» + сигнал «ждёт» (глиф и число, при нуле их нет) + часы;
 * до трёх персонажей 96×96, под каждым имя и статус одной строкой (строки 5 и 6 сетки, как на эталоне
 * refs/v4/home.png); 4-я колонка — «+ Новый агент» одной строкой на линии имён, текстом. «Скрыто N» с главного
 * убрано: третьей строки над подсказкой нет, число живёт на S6'. Раскладка зависит от набора колонок и
 * `needs_you > 0` (яркость персонажа и текста); свайп (курсор ▶) и новая фраза статуса меняют только текст →
 * textContainerUpgrade без пересборки и без пересылки картинок (F5-5, F31-4).
 */
export function idleScreen(s: AppState): PageSpec {
  const rows = tileRows(s)
  const { integrations, agent, incoming, incoming_from } = s.status
  const cursor = Math.min(s.tileIndex, rows.length - 1)
  // Есть canvas — ряд колонок одним кадром (плюс и стопка — картинки, подпись под ними); нет — прежний текст.
  const frame = bigTextSupported()
  const cols = rows.map((row, k): TileCol => {
    const selected = k === cursor
    if (row.kind === 'agent') {
      const hot = row.tile.needs_you > 0
      return {
        character: { name: characterOf(row.tile), frame: 'idle', size: 96 },
        built: builtOf(row.tile),
        tone: hot ? 'bright' : 'dim',
        lines: [
          copy.idle.name(row.tile.name),
          selected ? copy.idle.statusFull(row.tile.line) : copy.idle.status(row.tile.line),
        ],
        runMs: selected ? s.marqueeMs : undefined,
        selected,
        hot,
      }
    }
    return {
      lines: [
        row.kind === 'more'
          ? copy.idle.more(row.n)
          : frame
            ? copy.idle.newAgentLabel
            : copy.idle.newAgentRow,
      ],
      kind: row.kind,
      selected,
      hot: false,
    }
  })
  // Тихие состояния занимают место подсказки: ИИ не подключён, серия сообщений ещё собирается.
  const toast = integrations.ai !== 'down' && incoming > 0
  return tilesPage({
    head: copy.idle.header(agent === 'paused'),
    nowMs: s.nowMs,
    signal: needYouTotal(s),
    cols,
    row: frame,
    toast,
    hint:
      // live и Telegram не подключён: пользователь только вошёл из плагина, вход — на телефоне.
      s.status.mode === 'live' && integrations.telegram === 'down'
        ? copy.idle.tgDown
        : integrations.ai === 'down'
          ? copy.idle.aiDown
          : toast
            ? copy.idle.incoming(incoming, incoming_from)
            : copy.idle.hint,
  })
}
