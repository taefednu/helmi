import { characterOf } from '../characters'
import { needYouTotal, tileRows, type AppState } from '../../state/machine'
import { copy } from '../../copy'
import { tilesPage, type TileCol } from './layout'
import type { PageSpec } from './page'

/**
 * Главный экран Helmi (S1', шаблон B «Плитки»): шапка «HELMI» + сигнал «ждёт» (глиф и число, при нуле их нет) + часы;
 * до трёх персонажей 96×96, под каждым имя и статус одной строкой, «скрыто N» третьей; 4-я колонка — «+ Новый агент»
 * текстом. Раскладка зависит от набора колонок и `needs_you > 0` (яркость персонажа и текста); свайп (курсор ▶)
 * и новая фраза статуса меняют только текст → textContainerUpgrade без пересборки и без пересылки картинок (F5-5, F31-4).
 */
export function idleScreen(s: AppState): PageSpec {
  const rows = tileRows(s)
  const { integrations, agent, incoming, incoming_from, hidden_today } = s.status
  const cursor = Math.min(s.tileIndex, rows.length - 1)
  const cols = rows.map((row, k): TileCol => {
    const selected = k === cursor
    if (row.kind === 'agent') {
      const hot = row.tile.needs_you > 0
      // «скрыл N» — только у Входящих и только если триаж что-то скрыл (решение 27.11).
      const hidden = row.tile.id === 'inbox' ? (hidden_today ?? 0) : 0
      return {
        character: { name: characterOf(row.tile), frame: 'idle', size: 96 },
        tone: hot ? 'bright' : 'dim',
        lines: [
          copy.idle.name(row.tile.name),
          copy.idle.status(row.tile.line),
          ...(hidden > 0 ? [copy.idle.hidden(hidden)] : []),
        ],
        selected,
        hot,
      }
    }
    return {
      lines:
        row.kind === 'more'
          ? [copy.idle.more(row.n)]
          : [copy.idle.newAgent, copy.idle.newAgentLabel],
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
    toast,
    hint:
      integrations.ai === 'down'
        ? copy.idle.aiDown
        : toast
          ? copy.idle.incoming(incoming, incoming_from)
          : copy.idle.hint,
  })
}
