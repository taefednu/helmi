import { caps } from './page'
import { describe, expect, it } from 'vitest'
import {
  CreateStartUpPageContainer,
  ImageContainerProperty,
  TextContainerProperty,
  validateEvenHubPageContainer,
} from '@evenrealities/even_hub_sdk'
import type { Item } from '../../api/types'
import { copy, dictionaries, setLang } from '../../copy'
import { BUDGET } from '../../lib/budget'
import { seedItems } from '../../mocks/seed'
import { initialState, itemActsOf, reduce, type AppState } from '../../state/machine'
import { pageFor, type PageSpec } from './index'
import { textPx } from './page'
import { overflows } from '../fit'
import { config } from '../../config'

const NOW = new Date('2026-11-26T15:05:00+05:00')
const items = seedItems(NOW)
const seg = new Intl.Segmenter()
const len = (s: string) => Array.from(seg.segment(s)).length

const base = (over: Partial<AppState>): AppState => ({
  ...initialState('idle'),
  nowMs: NOW.getTime(),
  items,
  ...over,
})
const list = (agentId: string, itemIndex = 0, list: Item[] = items): AppState =>
  base({ screen: 'agent', agentId, itemIndex, items: list })
const open = (itemId: string, acted = false): AppState => {
  const item = items.find((i) => i.id === itemId)
  if (!item) throw new Error(itemId)
  return base({ screen: 'item', agentId: item.agent_id, itemIndex: 0, acted, items: [item] })
}

/** Снимок экрана: имя, яркость, ввод и текст каждого контейнера. */
const dump = (p: PageSpec): string =>
  [
    ...(p.images ?? []).map((i) => `[img ${i.name} ${i.w}x${i.h} ${i.icon}/${i.tone}]`),
    ...p.containers.map(
      (c) =>
        `${c.name} b${c.brightness}${c.capture ? ' ★input' : ''}${c.borderWidth ? ' frame' : ''}: ${JSON.stringify(c.content)}`,
    ),
  ].join('\n')

function structure(p: PageSpec): void {
  expect(p.containers.length).toBeLessThanOrEqual(8)
  expect((p.images ?? []).length).toBeLessThanOrEqual(4)
  expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
  const res = validateEvenHubPageContainer(
    new CreateStartUpPageContainer({
      containerTotalNum: p.containers.length + (p.images?.length ?? 0),
      textObject: p.containers.map(
        (c) =>
          new TextContainerProperty({
            xPosition: c.x,
            yPosition: c.y,
            width: c.w,
            height: c.h,
            containerID: c.id,
            containerName: c.name,
            isEventCapture: c.capture ? 1 : 0,
            content: c.content,
            textColor: c.brightness,
          }),
      ),
      imageObject: p.images?.map(
        (i) =>
          new ImageContainerProperty({
            xPosition: i.x,
            yPosition: i.y,
            width: i.w,
            height: i.h,
            containerID: i.id,
            containerName: i.name,
          }),
      ),
    }),
  )
  expect(res.valid, JSON.stringify(res)).toBe(true)
  const ids = [...p.containers.map((c) => c.id), ...(p.images ?? []).map((i) => i.id)]
  expect(new Set(ids).size).toBe(ids.length)
  for (const c of [...p.containers, ...(p.images ?? [])]) {
    expect(c.x + c.w).toBeLessThanOrEqual(576)
    expect(c.y + c.h).toBeLessThanOrEqual(288)
  }
}

describe('S6: one component renders any agent from Item[] (F6-1)', () => {
  it.each(['errands', 'clients', 'pitcher'])('%s', (agent) => {
    const p = pageFor(list(agent))
    structure(p)
    expect(dump(p)).toMatchSnapshot()
  })

  it('cursor ▶ is on one row only, and moves with the swipe', () => {
    const rows = (idx: number) =>
      pageFor(list('errands', idx))
        .containers.filter((c) => c.name.startsWith('item'))
        .map((c) => c.content.startsWith(copy.agent.row(true, '', '').slice(0, 1)))
    expect(rows(0)).toEqual([true, false, false])
    expect(rows(2)).toEqual([false, false, true])
  })

  it('brightness: needs_you 4, waiting 3, done 2 (F6-3 / glasses-ux-v2 §2.6)', () => {
    const b = pageFor(list('errands')).containers.filter((c) => c.name.startsWith('item'))
    expect(b.map((c) => c.brightness)).toEqual([4, 3, 2])
    expect(b.map((c) => c.content.match(/[★◐■]/)?.[0])).toEqual(['★', '◐', '■'])
  })

  it('every row has two lines; header is the icon plus the agent name, without «Helmi» (F6-4)', () => {
    const p = pageFor(list('errands'))
    for (const c of p.containers.filter((x) => x.name.startsWith('item')))
      expect(c.content.split('\n')).toHaveLength(2)
    const hdr = p.containers.find((c) => c.name === 'hdr')
    expect(hdr?.content).toBe(caps(copy.agent.names.errands))
    expect(JSON.stringify(p)).not.toMatch(/Helmi|Nod/)
    expect(p.images?.[0]).toMatchObject({
      x: 12,
      y: 12,
      w: 128,
      h: 128,
      character: { name: 'negotiator', size: 128 },
    })
    // текст в колонке x ≥ 156; левее только имя персонажа под картинкой
    for (const c of p.containers)
      if (c.name === 'cname') expect(c.y).toBeGreaterThanOrEqual(140)
      else expect(c.x, c.name).toBeGreaterThanOrEqual(156)
  })

  it('every row line fits the 408 px column without wrapping (en and ru estimates)', () => {
    for (const lang of ['en', 'ru'] as const) {
      setLang(lang)
      const rows = pageFor(list('errands')).containers.filter((x) => x.name.startsWith('item'))
      for (const c of rows)
        for (const l of c.content.split('\n'))
          expect(textPx(l), `${lang} ${l}`).toBeLessThanOrEqual(c.w - 2 * c.padding)
    }
    setLang(config.lang)
  })

  it('a custom agent gets the rookie and the generic name', () => {
    const custom = items.map((i) => ({ ...i, agent_id: 'my-agent' }))
    const p = pageFor(list('my-agent', 0, custom))
    expect(p.images?.[0]?.character?.name).toBe('rookie')
    expect(p.containers.find((c) => c.name === 'hdr')?.content).toBe(caps(copy.agent.names.generic))
  })

  it('shows at most three items; a longer list scrolls with the cursor (swipe)', () => {
    const many = Array.from({ length: 8 }, (_, i) => ({
      ...(items[0] as Item),
      id: `m${i}`,
      title: `Дело ${i}`,
      agent_id: 'errands',
    }))
    const at = (idx: number) =>
      pageFor(list('errands', idx, many)).containers.filter((c) => c.name.startsWith('item'))
    expect(at(0)).toHaveLength(3)
    expect(at(7).map((c) => c.content.split('\n')[0])).toEqual([
      '   ★ Дело 5',
      '   ★ Дело 6',
      '▶ ★ Дело 7',
    ])
  })

  it('empty state: the phrase, no rows, back hint', () => {
    const p = pageFor(list('errands', 0, []))
    structure(p)
    expect(dump(p)).toMatchSnapshot()
    expect(p.containers.find((c) => c.name === 'item1')?.content).toBe(copy.agent.empty)
    expect(dictionaries.ru.agent.empty).toBe('Всё сделано. Новых дел нет.')
  })

  it('long title and line stay inside the budget', () => {
    const long = items.map((i) => ({ ...i, title: 'Я'.repeat(46), line: 'Ы'.repeat(46) }))
    for (const c of pageFor(list('errands', 0, long)).containers)
      for (const l of c.content.split('\n')) expect(len(l)).toBeLessThanOrEqual(BUDGET.line)
  })
})

describe('S7: the item (F6-3)', () => {
  it.each([
    ['needs_you', 'seed-item-errands-alina'],
    ['waiting', 'seed-item-errands-acts'],
    ['done', 'seed-item-errands-invoice'],
    ['failed', 'seed-item-clients-invoice'],
    ['working', 'seed-item-pitcher-deck'],
  ])('%s', (_state, id) => {
    const p = pageFor(open(id))
    structure(p)
    expect(dump(p)).toMatchSnapshot()
    expect(p.containers.find((c) => c.name === 'was')?.brightness).toBe(2)
  })

  it('was is dim, now is plain, the action is bright and framed (needs_you)', () => {
    const c = Object.fromEntries(
      pageFor(open('seed-item-errands-alina')).containers.map((x) => [x.name, x]),
    )
    expect([c['was']?.brightness, c['now']?.brightness, c['sel']?.brightness]).toEqual([2, 3, 4])
    expect(c['sel']?.content.startsWith('▶ ')).toBe(true)
    expect(c['sel']?.borderWidth).toBe(1)
    expect(c['hdr']?.content).toContain(caps(copy.agent.names.errands))
    expect(len(c['hdr']?.content ?? '')).toBeLessThanOrEqual(BUDGET.header)
  })

  it('header: agent · with; agent alone without «with»; wraps by word', () => {
    const hdr = (id: string) => pageFor(open(id)).containers.find((c) => c.name === 'hdr')?.content
    expect(hdr('seed-item-errands-alina')).toBe(caps(`${copy.agent.names.errands} · Alina`))
    expect(hdr('seed-item-pitcher-deck')).toBe(caps(copy.agent.names.pitcher))
    const now = (text: string) =>
      pageFor(
        base({
          screen: 'item',
          agentId: 'errands',
          items: items.map((i) => ({ ...i, now: text })),
        }),
      ).containers.find((c) => c.name === 'now')?.content
    // Перенос по ширине шрифта (400 px колонки), по слову: «16:00» не рвётся.
    const long = 'x'.repeat(34)
    expect(now(long + ' 16:00 ok')).toBe(long + '\n16:00 ok')
  })

  it('done: «now» starts with ■ and the action is the receipt', () => {
    const c = Object.fromEntries(
      pageFor(open('seed-item-errands-invoice')).containers.map((x) => [x.name, x]),
    )
    expect(c['now']?.content.startsWith('■ ')).toBe(true)
    expect(c['sel']?.content).toBe(copy.card.pick(copy.agent.did.receipt))
  })

  it('after a tap in mock the hint says that it is not available yet', () => {
    const p = pageFor(open('seed-item-errands-alina', true))
    expect(p.containers.find((c) => c.name === 'rest')?.content).toBe(copy.agent.hint.unavailable)
  })

  it('no text anywhere says «Helmi» (F6-4)', () => {
    for (const i of items) expect(JSON.stringify(pageFor(open(i.id)))).not.toMatch(/Helmi|Nod/)
  })

  it('S9 while an agent works shows the agent header, up to 3 steps and the slow line', () => {
    const s = base({
      screen: 'thinking',
      agentId: 'errands',
      actingItem: 'seed-item-errands-alina',
      steps: ['a', 'b', 'c'],
      slow: true,
    })
    const p = pageFor(s)
    const by = Object.fromEntries(p.containers.map((c) => [c.name, c]))
    expect(by.hdr).toMatchObject({ content: 'ERRANDS', brightness: 2 })
    expect(p.images?.[0]).toMatchObject({ icon: 'errands' })
    expect(by.work).toMatchObject({
      content: copy.thinking.working(
        items.find((i) => i.id === 'seed-item-errands-alina')?.title ?? '',
      ),
      brightness: 4,
    })
    expect(by.steps?.content.split('\n')).toEqual(['a', 'b', 'c', copy.thinking.still])
    expect(by.steps?.brightness).toBeLessThan(4)
    expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
    expect(pageFor({ ...s, actingItem: null, agentId: null }).containers[0]?.content).not.toContain(
      'Errands',
    )
  })
})

describe('F2-11: hidden count on the empty Inbox', () => {
  const inbox = (hidden: number | undefined) =>
    base({
      screen: 'agent',
      agentId: 'inbox',
      items: [],
      status: { ...initialState().status, hidden_today: hidden },
    })
  const row = (s: AppState, name: string) =>
    pageFor(s).containers.find((c) => c.name === name)?.content

  it('shows «Today I hid N…» from status under the empty line', () => {
    expect(row(inbox(37), 'item1')).toBe(copy.agent.empty)
    expect(row(inbox(37), 'item2')).toBe(copy.agent.hiddenToday(37))
    expect(row(inbox(37), 'item2')).toContain('37')
    expect(row(inbox(5), 'item2')).toContain('5')
  })
  it('nothing hidden (0 or no field) and other agents: no line', () => {
    expect(row(inbox(0), 'item2')).toBe('')
    expect(row(inbox(undefined), 'item2')).toBe('')
    expect(row({ ...inbox(37), agentId: 'errands' }, 'item2')).toBe('')
  })
})

describe('S4: Inbox by people', () => {
  const s = base({
    screen: 'people',
    agentId: 'inbox',
    queue: ['Amal', 'Client X', 'Alina'].map((from, i) => ({
      id: String(i),
      version: 1,
      status: 'pending' as const,
      created_at: '2026-11-26T10:00:00Z',
      source: 'incoming' as const,
      from,
      gist: `gist of ${from}`,
      proposal: 'p',
      preview: 'v',
      actions: [],
    })),
    personIndex: 1,
  })
  it('header, one row per sender with ▶ on the cursor, one input', () => {
    const p = pageFor(s)
    structure(p)
    expect(p.menu).toBe(true)
    const get = (n: string) => p.containers.find((c) => c.name === n)?.content
    expect(get('hdr')).toBe(caps(copy.people.title))
    expect(get('who1')).toBe('   Amal — gist of Amal')
    expect(get('who2')).toBe('▶ Client X — gist of Client X')
    expect(get('hint')).toBe(copy.people.hint)
  })
  it('no people: the empty phrase', () => {
    const p = pageFor({ ...s, queue: [] })
    expect(p.containers.find((c) => c.name === 'who1')?.content).toBe(copy.agent.empty)
  })
})

describe('S7: the actions menu from the item data (ux-v3)', () => {
  const gest = (s: AppState, g: 'tap' | 'swipe_down' | 'swipe_up' | 'double_tap') =>
    reduce(s, { kind: 'gesture', gesture: g })
  const ready = (id: string): AppState => ({ ...open(id), itemId: id, screenMs: 99_999 })
  const get = (p: PageSpec, n: string) => p.containers.find((c) => c.name === n)

  it('the question of the agent in the frame, then «Say it differently» and «Back» dim', () => {
    const p = pageFor(open('seed-item-errands-alina'))
    // вопрос целиком (не обрезан «…»), перенесён на 2 строки рамки; рамка выросла вверх, не вниз
    const sel = get(p, 'sel')
    expect(sel?.content.replace(/\n/g, ' ')).toBe(
      copy.card.pick(copy.agent.act('Offer her 16:30 and add it to the calendar?')),
    )
    // по замеру шрифта вопрос сида (393 px) влезает в одну строку рамки (400 px); длиннее — переносится, не режется
    expect(sel && overflows(sel)).toBe(false)
    expect(sel?.content).not.toContain('…')
    expect((sel?.y ?? 0) + (sel?.h ?? 0)).toBeLessThanOrEqual(get(p, 'rest')?.y ?? 0)
    expect(get(p, 'now')?.content).not.toContain('…') // текст дела не пострадал
    for (const c of p.containers.filter((x) => ['was', 'now', 'chain'].includes(x.name)))
      expect(c.y + c.h, c.name).toBeLessThanOrEqual(sel?.y ?? 0)
    expect(get(p, 'rest')?.content).toBe(
      [copy.card.act.edit, copy.card.act.back].join(copy.card.gap),
    )
    expect(itemActsOf(open('seed-item-errands-alina'))).toEqual(['act', 'say', 'back'])
  })

  it('swipe moves the choice; tap on «Back» returns to the list, tap on «Say it differently» listens', () => {
    const s = ready('seed-item-errands-alina')
    const say = gest(s, 'swipe_down').state
    expect(get(pageFor(say), 'sel')?.content).toBe(copy.card.pick(copy.card.act.edit))
    expect(gest(say, 'tap').state).toMatchObject({ screen: 'listening' })
    const back = gest(gest(say, 'swipe_down').state, 'tap').state
    expect(back).toMatchObject({ screen: 'agent', itemId: null })
    expect(gest(s, 'double_tap').state.screen).toBe('agent') // двойной тап — назад, как было
  })

  it('layout: persona 128 at (12, 12), the name under it, the column right of x=156, one input, <= 4 images', () => {
    for (const i of items) {
      const p = pageFor(open(i.id))
      expect(p.images?.[0]).toMatchObject({ x: 12, y: 12, w: 128, h: 128 })
      expect(p.images?.length).toBeLessThanOrEqual(4)
      expect(p.containers.filter((c) => c.capture)).toHaveLength(1)
      for (const c of p.containers.filter((x) => x.name !== 'cname'))
        expect(c.x, c.name).toBeGreaterThanOrEqual(156)
      const frame = get(p, 'sel')
      for (const c of p.containers.filter((x) => ['was', 'now', 'chain', 'hdr'].includes(x.name)))
        expect(c.y + c.h, `${i.id} ${c.name}`).toBeLessThanOrEqual(frame?.y ?? 0)
    }
  })
})
