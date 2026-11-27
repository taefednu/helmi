import { characterOf } from '../characters'
import { needYouTotal, tileRows, type AppState } from '../../state/machine'
import { copy } from '../../copy'
import { join, type ContainerSpec, type ImageSpec, type PageSpec } from './page'

/**
 * Главный экран Helmi (S1', glasses-ux-v3): шапка, до трёх персонажей 96×96 в колонках по 144 px,
 * под каждым имя и статус; 4-я колонка — «+ Новый агент» текстом. Раскладка зависит только от набора
 * колонок и `needs_you > 0` (яркий персонаж и текст); свайп (курсор ▶) и новая фраза статуса меняют
 * только текст → textContainerUpgrade без пересборки и без пересылки картинок (F5-5, F31-4).
 */
export function idleScreen(s: AppState): PageSpec {
  const rows = tileRows(s)
  const { integrations, agent, incoming, incoming_from, hidden_today } = s.status
  const need = needYouTotal(s)
  const cursor = Math.min(s.tileIndex, rows.length - 1)

  const images: ImageSpec[] = []
  const tiles: ContainerSpec[] = rows.map((row, k) => {
    const hot = row.kind === 'agent' && row.tile.needs_you > 0
    const selected = k === cursor
    let content: string
    if (row.kind === 'agent') {
      images.push({
        id: 1 + k,
        name: 'p' + (k + 1),
        x: 144 * k + 24,
        y: 40,
        w: 96,
        h: 96,
        character: { name: characterOf(row.tile), frame: 'idle', size: 96 },
        tone: hot ? 'bright' : 'dim',
      })
      // «скрыл N» — только у Входящих и только если триаж что-то скрыл.
      const hidden = row.tile.id === 'inbox' ? (hidden_today ?? 0) : 0
      content = join(
        copy.idle.name(selected, row.tile.name),
        copy.idle.status(row.tile.line),
        hidden > 0 && copy.idle.hidden(hidden),
      )
    } else
      content =
        row.kind === 'more'
          ? copy.idle.more(selected, row.n)
          : join(copy.idle.newAgent(selected), copy.idle.newAgentLabel)
    return {
      id: 7 + k,
      name: 't' + (k + 1),
      x: 144 * k,
      y: 140,
      w: 144,
      h: 112,
      content,
      capture: false,
      brightness: hot ? 4 : 2,
      // Рамки нет: выбранную колонку показывает только ▶ (рамка меняла бы раскладку и слала картинки заново).
      padding: 4,
    }
  })

  return {
    menu: true,
    images,
    containers: [
      {
        id: 5,
        name: 'hdr',
        x: 0,
        y: 0,
        w: 440,
        h: 36,
        content: copy.idle.header(agent === 'paused', need),
        capture: false,
        brightness: need > 0 ? 4 : 3,
        padding: 4,
      },
      {
        id: 6,
        name: 'time',
        x: 448,
        y: 0,
        w: 128,
        h: 36,
        content: copy.idle.clock(new Date(s.nowMs)),
        capture: false,
        brightness: 1,
        padding: 4,
      },
      ...tiles,
      {
        id: 11,
        name: 'ftr',
        x: 0,
        y: 252,
        w: 576,
        h: 36,
        // Тихие состояния занимают место подсказки: ИИ не подключён, серия сообщений ещё собирается.
        content: join(
          integrations.ai === 'down'
            ? copy.idle.aiDown
            : incoming > 0
              ? copy.idle.incoming(incoming, incoming_from)
              : copy.idle.hint,
        ),
        capture: true,
        brightness: 1,
        padding: 4,
      },
    ],
  }
}
