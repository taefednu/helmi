import { z } from 'zod'
import { createPhoneFetch, type PhoneFetch } from '../api/phone'
import { PHONE_RETRY_MS } from '../config'
import { phoneCopy } from '../copy'
import { installShim, type PhoneHost, type ShimWindow } from './shim'

/** Крючок, который вызывает вставка в srcdoc; окно страницы свежее на каждую навигацию. */
const HOOK = '__helmiShim'
/** Крючок кнопки «Повторить» на экране ошибки. */
const RETRY = '__helmiRetry'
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
  const btn = retry ? tag('button', `style="${bcss}" onclick="parent.${RETRY}()"`, esc(retry)) : ''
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
  const frame = document.createElement('iframe')
  frame.style.cssText = 'border:0;width:100%;height:100%;display:block'
  o.mount.append(frame)
  const open = o.open ?? ((u) => void window.open(u, '_blank'))
  const win = window as unknown as Record<string, unknown>

  let url = HOME
  let seq = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  /** Экран ошибки: кнопка и таймер повторяют то, что не загрузилось. */
  const fail = (mine: number, again: () => void, auto = true): void => {
    if (mine !== seq) return
    frame.srcdoc = messageHtml(phoneCopy().loadFailed, phoneCopy().retry)
    win[RETRY] = again
    clearTimeout(timer)
    if (auto) timer = setTimeout(() => mine === seq && again(), PHONE_RETRY_MS)
  }
  const show = async (to: string, host: PhoneHost): Promise<void> => {
    const mine = ++seq
    url = to
    try {
      const res = await host.fetch(to)
      if (res.status === 401) {
        if (mine === seq) o.onUnauthorized?.()
        return
      }
      if (res.status >= 500) throw new Error('http')
      const html = withShim(await res.text(), o.apiUrl)
      if (mine === seq) frame.srcdoc = html
    } catch {
      // Бэкенд отвечает, а страница не открылась (редирект на tg://…): повтор не поможет, только кнопка.
      const online = await host.fetch(STATUS).then(
        (r) => r.status < 500,
        () => false,
      )
      fail(mine, () => void show(to, host), !online)
    }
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
        if (mine === seq) void show(home, host)
      }
      void boot()
    },
    say(text) {
      seq++
      clearTimeout(timer)
      frame.srcdoc = messageHtml(text)
    },
    reset() {
      seq++
      clearTimeout(timer)
      win[HOOK] = undefined
      win[RETRY] = undefined
      frame.srcdoc = ''
    },
  }
}
