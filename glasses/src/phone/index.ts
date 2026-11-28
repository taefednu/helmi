import { z } from 'zod'
import { createPhoneFetch, type PhoneFetch } from '../api/phone'
import { phoneCopy } from '../copy'
import { installShim, type PhoneHost, type ShimWindow } from './shim'

/** Крючок, который вызывает вставка в srcdoc; окно страницы свежее на каждую навигацию. */
const HOOK = '__helmiShim'
/** Крючок кнопки «Повторить» на экране ошибки. */
const RETRY = '__helmiRetry'
/** Первая страница телефона и вход в Telegram (для ожидающего пользователя). */
const HOME = '/m'
const TELEGRAM = '/m/telegram'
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
  const btn = retry ? tag('button', `onclick="parent.${RETRY}()"`, esc(retry)) : ''
  return tag('body', `style="${css};text-align:center"`, `<p>${esc(text)}</p>${btn}`)
}

/**
 * Страница `/m` для srcdoc: адрес API как base (картинки), шим до всех скриптов страницы.
 * Окно iframe — того же origin, что плагин, так что `parent` доступен.
 */
export function withShim(html: string, apiUrl: string): string {
  const base = ['<base', `href="${encodeURI(apiUrl)}/">`].join(' ') // разметка, не текст для людей
  const hook = `<script>parent.${HOOK}(window)</script>`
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
  const frame = document.createElement('iframe')
  frame.style.cssText = 'border:0;width:100%;height:100%;display:block'
  o.mount.append(frame)
  const open = o.open ?? ((u) => void window.open(u, '_blank'))
  const win = window as unknown as Record<string, unknown>

  let url = HOME
  let seq = 0
  const show = async (to: string, host: PhoneHost): Promise<void> => {
    const mine = ++seq
    url = to
    let html: string
    try {
      const res = await host.fetch(to)
      if (res.status >= 500) throw new Error('http')
      html = withShim(await res.text(), o.apiUrl)
    } catch {
      html = messageHtml(phoneCopy().loadFailed, phoneCopy().retry)
    }
    if (mine === seq) frame.srcdoc = html
  }

  return {
    start(token) {
      const fetcher = createPhoneFetch(o.apiUrl, token, o.fetch)
      const host: PhoneHost = {
        fetch: fetcher,
        go: (u) => void show(u, host),
        reload: () => void show(url, host),
        open,
        google: () => void openGoogle(fetcher, open).catch(() => undefined),
        apiUrl: o.apiUrl,
      }
      win[HOOK] = (w: ShimWindow) => installShim(w, host)
      win[RETRY] = () => host.reload()
      const mine = ++seq
      // Ожидающий пользователь (Telegram не подключён) начинает со входа в Telegram.
      void (async () => {
        let home = HOME
        try {
          const st = Status.parse(await (await fetcher('/m/api/status')).json())
          if (!st.telegram) home = TELEGRAM
        } catch {
          // статус недоступен: обычная главная, ошибку загрузки покажет show
        }
        if (mine === seq) void show(home, host)
      })()
    },
    say(text) {
      seq++
      frame.srcdoc = messageHtml(text)
    },
    reset() {
      seq++
      win[HOOK] = undefined
      win[RETRY] = undefined
      frame.srcdoc = ''
    },
  }
}
