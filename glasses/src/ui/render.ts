import {
  CreateStartUpPageContainer,
  ImageContainerProperty,
  ImageRawDataUpdate,
  ImageRawDataUpdateResult,
  MenuContainerProperty,
  MenuItemProperty,
  RebuildPageContainer,
  StartUpPageCreateResult,
  TextContainerProperty,
  TextContainerUpgrade,
  type EvenAppBridge,
} from '@evenrealities/even_hub_sdk'
import type { AppState } from '../state/machine'
import { characterData } from './characters'
import { renderBigText, type BigText } from '../lib/bigtext'
import { frameTile, renderFrame } from '../lib/frame'
import { ROW, renderRow, type AgentCol } from '../lib/rowframe'
import { glyphData } from './glyphs'
import { iconData } from './icons'
import { fitPage } from './fit'
import { menuItems } from './menu'
import { pageFor, type ContainerSpec, type ImageSpec, type PageSpec } from './screens'

/** Готовые крупные картинки по содержимому: «✓ Готово» не зависит от данных и появляется сразу после тапа. */
const bigMemo = new Map<string, string | null>()
function bigCached(t: BigText, w: number, h: number, tone: 'bright' | 'dim'): string | null {
  const key = JSON.stringify([t, w, h, tone])
  const hit = bigMemo.get(key)
  if (hit !== undefined) return hit
  const out = renderBigText(t, w, h, tone)
  if (bigMemo.size >= 32) bigMemo.clear()
  bigMemo.set(key, out)
  return out
}

export type RenderBridge = Pick<
  EvenAppBridge,
  'createStartUpPageContainer' | 'rebuildPageContainer' | 'textContainerUpgrade'
> &
  Partial<Pick<EvenAppBridge, 'updateImageRawData'>>

const imageProperty = (i: ImageSpec) =>
  new ImageContainerProperty({
    xPosition: i.x,
    yPosition: i.y,
    width: i.w,
    height: i.h,
    containerID: i.id,
    containerName: i.name,
  })

const property = (c: ContainerSpec) =>
  new TextContainerProperty({
    xPosition: c.x,
    yPosition: c.y,
    width: c.w,
    height: c.h,
    borderWidth: c.borderWidth ?? 0,
    borderColor: 5,
    borderRadius: c.borderRadius ?? 0,
    paddingLength: c.padding,
    containerID: c.id,
    containerName: c.name,
    isEventCapture: c.capture ? 1 : 0,
    content: c.content,
    textColor: c.brightness,
  })

/** Раскладка без текста: если она не изменилась, хватит textContainerUpgrade. */
export const layoutKey = (p: PageSpec, menu: string): string =>
  JSON.stringify([
    p.containers.map((c) => ({ ...c, content: '' })),
    p.images ?? [],
    p.menu ? menu : null,
  ])

/** Логируем код/операцию, но не тексты карточек (приватность). */
const logFail = (op: string, code: unknown) => console.error('[nod] render failed', op, code)

/** PNG сборного аватара (base64) от бэкенда; null — нет сети/аватара, тогда рисуем запасного героя. */
export type BuiltAvatar = (
  parts: Record<string, string | number>,
  size: number,
  tone: 'bright' | 'dim',
) => Promise<string | null>

export function createRenderer(
  bridge: RenderBridge,
  screen: (s: AppState) => PageSpec = pageFor,
  built?: BuiltAvatar,
) {
  let created = false
  /** Что сейчас на очках; null = неизвестно (после сбоя), следующий render пересоберёт страницу. */
  let shown: { page: PageSpec; key: string } | null = null
  let latest: AppState | null = null
  let queue: Promise<void> = Promise.resolve()
  /** PNG собранных лиц по ключу «детали + размер + яркость» (F31b-1): уходим в сеть один раз, свайп и возврат на экран не тянут повторно. Неудачу не кэшируем: следующая страница попробует снова. */
  const faces = new Map<string, string>()
  const face = async (
    parts: Record<string, string | number>,
    size: number,
    tone: 'bright' | 'dim',
  ): Promise<string | null> => {
    if (!built) return null
    const key = JSON.stringify([parts, size, tone])
    const hit = faces.get(key)
    if (hit !== undefined) return hit
    const got = await built(parts, size, tone).catch(() => null)
    if (got) faces.set(key, got)
    return got
  }

  /** Данные картинок шлём только после create/rebuild: контейнеры при создании пустые. сбой не критичен. */
  async function sendImages(page: PageSpec): Promise<void> {
    /** Кадр S11'-img рисуется один раз на страницу, тайлы режутся из него. */
    const frames = new Map<object, Promise<HTMLCanvasElement | null>>()
    for (const i of page.images ?? []) {
      if (!bridge.updateImageRawData) return
      const remote = i.built ? await face(i.built, i.w, i.tone) : null
      // Крупный текст и глиф: нечем нарисовать / файла ещё нет — картинку не шлём, контейнер остаётся пустым.
      let tile: string | null | undefined
      if (i.frame && i.tile) {
        const f = i.frame
        const make = async (): Promise<HTMLCanvasElement | null> => {
          const remote = f.char.built ? await face(f.char.built, 96, i.tone) : null
          return renderFrame(f, remote ?? characterData(f.char.ref, i.tone)).catch(() => null)
        }
        const job = frames.get(f) ?? make()
        frames.set(f, job)
        const full = await job
        tile = full ? frameTile(full, i.tile.x, i.tile.y, i.w, i.h) : null
      }
      if (i.row && i.tile) {
        const r = i.row
        const make = async (): Promise<HTMLCanvasElement | null> => {
          // Лица колонок тянем заранее (png() у ряда синхронный); нет лица — герой колонки.
          const got = new Map<AgentCol, string>()
          await Promise.all(
            r.cols.map(async (c) => {
              const png =
                c.kind === 'agent' && c.built ? await face(c.built, ROW.size, c.tone) : null
              if (c.kind === 'agent' && png) got.set(c, png)
            }),
          )
          return renderRow(r, (c) => {
            try {
              return got.get(c) ?? characterData(c.char, c.tone)
            } catch {
              return null
            }
          }).catch(() => null)
        }
        const job = frames.get(r) ?? make()
        frames.set(r, job)
        const full = await job
        tile = full ? frameTile(full, i.tile.x, i.tile.y, i.w, i.h) : null
      }
      const own =
        i.frame || i.row
          ? tile
          : i.bigText
            ? bigCached(i.bigText, i.w, i.h, i.tone)
            : i.glyph
              ? glyphData(i.glyph, i.w === 32 ? 32 : 20, i.tone)
              : undefined
      if (own === null) continue
      const r = await bridge.updateImageRawData(
        new ImageRawDataUpdate({
          containerID: i.id,
          containerName: i.name,
          imageData:
            remote ??
            own ??
            (i.character
              ? characterData(i.character, i.tone)
              : iconData(i.icon ?? 'generic', i.tone, i.w === 64 ? 64 : 20)),
        }),
      )
      // Иконка — украшение: сбой логируем один раз и страницу не пересобираем (иначе мигание на каждом тике).
      if (r !== ImageRawDataUpdateResult.success) logFail('image', r)
    }
  }

  async function apply(state: AppState): Promise<void> {
    // Общий guard: текст, который не влез бы без прокрутки, режется «…» (иначе свайп уходит в прокрутку).
    const page = fitPage(screen(state))
    const items = menuItems(state)
    const key = layoutKey(page, JSON.stringify(items))
    const menuObject = page.menu
      ? new MenuContainerProperty({ menuItems: items.map((i) => new MenuItemProperty(i)) })
      : undefined
    const build = {
      containerTotalNum: page.containers.length + (page.images?.length ?? 0),
      textObject: page.containers.map(property),
      imageObject: page.images?.map(imageProperty),
    }

    if (!created) {
      const code = await bridge.createStartUpPageContainer(
        new CreateStartUpPageContainer({ ...build, menuObject }),
      )
      if (code === StartUpPageCreateResult.invalid) {
        // Страница плагина перезагрузилась (HMR, обновление): стартовый контейнер у очков уже есть,
        // create отвечает 1 и очки остаются пустыми. Пересобираем поверх него.
        const ok = await bridge.rebuildPageContainer(
          new RebuildPageContainer({ ...build, menuObject }),
        )
        if (!ok) return logFail('create', code)
      } else if (code !== StartUpPageCreateResult.success) return logFail('create', code)
      created = true
      await sendImages(page)
    } else if (shown?.key === key) {
      const before = shown.page.containers
      for (const c of page.containers) {
        const old = before.find((b) => b.id === c.id)?.content ?? ''
        if (old === c.content) continue
        const ok = await bridge.textContainerUpgrade(
          new TextContainerUpgrade({
            containerID: c.id,
            containerName: c.name,
            contentOffset: 0,
            // UTF-16 длина ≥ числа символов: замена всего старого текста
            contentLength: Math.max(old.length, c.content.length),
            content: c.content,
          }),
        )
        if (!ok) {
          shown = null
          return logFail('upgrade', c.name)
        }
      }
    } else {
      const ok = await bridge.rebuildPageContainer(
        new RebuildPageContainer({ ...build, menuObject }),
      )
      if (!ok) {
        shown = null
        return logFail('rebuild', false)
      }
      await sendImages(page)
    }
    shown = { page, key }
  }

  async function flush(): Promise<void> {
    const state = latest
    latest = null
    if (!state) return // более новый render уже отрисован
    try {
      await apply(state)
    } catch (e) {
      shown = null
      logFail('throw', e instanceof Error ? e.name : typeof e)
    }
  }

  return {
    /** Заранее рисует крупные картинки экрана в кэш (S9/S10 появляются мгновенно после жеста); на очки ничего не шлёт. */
    warm(state: AppState): void {
      for (const i of fitPage(screen(state)).images ?? [])
        if (i.bigText) bigCached(i.bigText, i.w, i.h, i.tone)
    },
    /** Вызовы моста идут строго по очереди; промежуточные состояния отбрасываются. */
    render(state: AppState): Promise<void> {
      latest = state
      queue = queue.then(flush)
      return queue
    },
  }
}
