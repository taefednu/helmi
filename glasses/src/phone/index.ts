import { z } from 'zod'
import { createPhoneFetch, type PhoneFetch } from '../api/phone'
import { PHONE_RETRY_MS } from '../config'
import { phoneCopy } from '../copy'
import { handleShimMessage, SHIM_SCRIPT, type PhoneHost } from './shim'

/** Первая страница телефона и вход в Telegram (для ожидающего пользователя). */
const HOME = '/m'
const TELEGRAM = '/m/telegram'
const STATUS = '/m/api/status'
/** Одноразовая ссылка на вход в Google для системного браузера (у него нет заголовка Authorization). */
const GOOGLE_LINK = '/m/api/google/link'
const GoogleLink = z.object({ url: z.string().url() })
const Status = z.object({ telegram: z.boolean() })

const esc = (t: string): string => t.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`)

/** Страница с одной фразой (ошибка загрузки, отказ входа); `retry` добавляет кнопку. */
export function messageHtml(text: string, retry?: string): string {
  const tag = (name: string, attrs: string, inner: string): string =>
    `<${name} ${attrs}>${inner}</${name}>`
  const css = 'font-family:system-ui;font-size:16px;background:#111;color:#eee;padding:24px'
  // тот же вид, что у кнопок страниц /m (backend/nod/pages.py)
  const bcss =
    'background:#3DDC6A;color:#06120A;border:0;border-radius:12px;padding:.7rem 1.2rem;font-size:16px;font-weight:600'
  const btn = retry
    ? tag('button', `style="${bcss}" onclick="parent.postMessage({helmi:'retry'},'*')"`, esc(retry))
    : ''
  return tag('body', `style="${css};text-align:center"`, `<p>${esc(text)}</p>${btn}`)
}

/**
 * Страница `/m` для srcdoc: адрес API как base (картинки), шим до всех скриптов страницы.
 * Окно iframe в песочнице (другой origin): шим говорит с плагином через postMessage.
 */
export function withShim(html: string, apiUrl: string): string {
  const base = ['<base', `href="${encodeURI(apiUrl)}/">`].join(' ') // разметка, не текст для людей
  const hook = `<script>${SHIM_SCRIPT}</script>`
  return /<head[^>]*>/i.test(html)
    ? html.replace(/<head[^>]*>/i, (m) => m + base + hook)
    : base + hook + html
}

/** Google не пускает вход во встроенном окне: внешний браузер, по одноразовой ссылке. */
export async function openGoogle(fetch: PhoneFetch, open: (url: string) => void): Promise<void> {
  const res = await fetch(GOOGLE_LINK)
  if (res.ok) open(GoogleLink.parse(await res.json()).url)
}

export interface PhoneOptions {
  apiUrl: string
  mount: HTMLElement
  fetch?: typeof fetch
  open?: (url: string) => void
  /** Бэкенд ответил 401: токен недействителен, плагин должен его сбросить. */
  onUnauthorized?: () => void
}

export interface Phone {
  /** Открыть телефонный экран с токеном очков. */
  start(token: string): void
  /** Одна фраза вместо страницы (отказ входа). */
  say(text: string): void
  /** Токен сброшен: экран пустеет, пока не придёт новый. */
  reset(): void
}

/** Телефонный экран плагина: страницы `/m` бэкенда у себя, с токеном очков. */
export function createPhone(o: PhoneOptions): Phone {
  // Окно создаётся лениво: iframe, живущий с загрузки плагина (до токена), в Windows-симуляторе
  // через ~15 с рвёт `fetch` самого плагина (прогон 29.11); без окна опрос сопряжения идёт.
  let current: HTMLIFrameElement | undefined
  const frameOf = (): HTMLIFrameElement => {
    if (current) return current
    const f = document.createElement('iframe')
    f.style.cssText = 'border:0;width:100%;height:100%;display:block'
    // Скрипты страницы можно, `allow-same-origin` нельзя: иначе мост очков заново цепляется к окну
    // страницы и ввод очков перестаёт доходить до плагина (живой прогон 29.11), а токен был бы виден странице.
    f.setAttribute('sandbox', 'allow-scripts')
    o.mount.append(f)
    current = f
    return f
  }
  const open = o.open ?? ((u) => void window.open(u, '_blank'))

  let url = HOME
  let host: PhoneHost | undefined
  let retry: () => void = () => undefined
  let seq = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  /** Экран ошибки: кнопка и таймер повторяют то, что не загрузилось. */
  const fail = (mine: number, again: () => void, auto = true): void => {
    if (mine !== seq) return
    frameOf().srcdoc = messageHtml(phoneCopy().loadFailed, phoneCopy().retry)
    retry = again
    clearTimeout(timer)
    if (auto) timer = setTimeout(() => mine === seq && again(), PHONE_RETRY_MS)
  }
  const show = async (to: string, h: PhoneHost): Promise<void> => {
    const mine = ++seq
    url = to
    try {
      const res = await h.fetch(to)
      if (res.status === 401) {
        if (mine === seq) o.onUnauthorized?.()
        return
      }
      if (res.status >= 500) throw new Error('http')
      const html = withShim(await res.text(), o.apiUrl)
      if (mine === seq) frameOf().srcdoc = html
    } catch {
      // Бэкенд отвечает, а страница не открылась (редирект на tg://…): повтор не поможет, только кнопка.
      const online = await h.fetch(STATUS).then(
        (r) => r.status < 500,
        () => false,
      )
      fail(mine, () => void show(to, h), !online)
    }
  }

  // Сообщения принимаются только от нашего iframe (в песочнице его origin — «null»).
  window.addEventListener('message', (e) => {
    const target = current?.contentWindow
    if (!host || !target || e.source !== target) return
    void handleShimMessage(
      host,
      e.data,
      (m) => target.postMessage(m, '*'),
      () => retry(),
    )
  })

  return {
    start(token) {
      const fetcher = createPhoneFetch(o.apiUrl, token, o.fetch)
      const h: PhoneHost = {
        fetch: fetcher,
        go: (u) => void show(u, h),
        reload: () => void show(url, h),
        open,
        google: () => void openGoogle(fetcher, open).catch(() => undefined),
        apiUrl: o.apiUrl,
      }
      host = h
      // Ожидающий пользователь (Telegram не подключён) начинает со входа в Telegram;
      // статус недоступен (бэкенд лежит) — экран ошибки, повтор начинает заново со статуса.
      const boot = async (): Promise<void> => {
        const mine = ++seq
        let res: Response
        try {
          res = await fetcher(STATUS)
          if (res.status === 401) {
            if (mine === seq) o.onUnauthorized?.()
            return
          }
          if (res.status >= 500) throw new Error('http')
        } catch {
          fail(mine, () => void boot())
          return
        }
        const st = Status.safeParse(await res.json().catch(() => null))
        const home = st.success && !st.data.telegram ? TELEGRAM : HOME
        if (mine === seq) void show(home, h)
      }
      void boot()
    },
    say(text) {
      seq++
      clearTimeout(timer)
      frameOf().srcdoc = messageHtml(text)
    },
    reset() {
      seq++
      clearTimeout(timer)
      host = undefined
      retry = () => undefined
      current?.remove()
      current = undefined
    },
  }
}
