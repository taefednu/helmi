import { needYouTotal, tileRows, type AppState } from '../../state/machine'
import { copy } from '../../copy'
import { join, type ContainerSpec, type ImageSpec, type PageSpec } from './page'

/**
 * Главный экран Helmi (S1, glasses-ux-v2 §3): шапка, иконки агентов в ряд, под ними по строке на агента,
 * подсказка. Раскладка зависит только от набора плиток и их `needs_you > 0` (яркая иконка и яркость текста);
 * свайп (курсор ▶) и новая фраза статуса меняют только текст → textContainerUpgrade без пересборки
 * и без пересылки картинок (F5-5).
 */
export function idleScreen(s: AppState): PageSpec {
  const rows = tileRows(s)
  const { integrations, agent, incoming, incoming_from } = s.status
  const need = needYouTotal(s)
  const cursor = Math.min(s.tileIndex, rows.length - 1)

  const images: ImageSpec[] = []
  const tiles: ContainerSpec[] = rows.map((row, k) => {
    const hot = row.kind === 'agent' && row.tile.needs_you > 0
    if (row.kind === 'agent')
      images.push({
        id: 1 + k,
        name: 'ic' + (k + 1),
        x: 144 * k + 40,
        y: 56,
        w: 64,
        h: 64,
        icon: row.tile.icon_key,
        tone: hot ? 'bright' : 'dim',
      })
    return {
      id: 7 + k,
      name: 't' + (k + 1),
      x: 0,
      y: 128 + 30 * k,
      w: 576,
      h: 30,
      content:
        row.kind === 'more'
          ? copy.idle.more(k === cursor, row.n)
          : copy.idle.tile(k === cursor, row.tile.name, row.tile.line),
      capture: false,
      brightness: hot ? 4 : 2,
      // Высота плитки 30: строка ~27 px + поля не влезают, хост рисует полосу прокрутки справа.
      // Рамки нет: выбранную плитку показывает только ▶, а «нужен ты» — яркость и иконка.
      padding: 0,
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
