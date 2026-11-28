import { createPhoneFetch } from '../api/phone'
import { installShim, type PhoneHost, type ShimWindow } from './shim'

/** Крючок, который вызывает вставка в srcdoc; окно страницы свежее на каждую навигацию. */
const HOOK = '__helmiShim'
/** Первая страница телефона. */
const HOME = '/m'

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

export interface PhoneOptions {
  apiUrl: string
  mount: HTMLElement
  fetch?: typeof fetch
  open?: (url: string) => void
}

/** Телефонный экран плагина: страницы `/m` бэкенда у себя, с токеном очков. Одна точка входа — `start(token)`. */
export function createPhone(o: PhoneOptions): { start(token: string): void } {
  const frame = document.createElement('iframe')
  frame.style.cssText = 'border:0;width:100%;height:100%;display:block'
  o.mount.append(frame)
  const open = o.open ?? ((u) => void window.open(u, '_blank'))

  let url = HOME
  let seq = 0
  const show = async (to: string, host: PhoneHost): Promise<void> => {
    const mine = ++seq
    url = to
    try {
      const html = await (await host.fetch(to)).text()
      if (mine === seq) frame.srcdoc = withShim(html, o.apiUrl)
    } catch {
      // Нет связи: остаётся прежняя страница (текст ошибки — в copy.ts, когда у телефона будет свой словарь).
    }
  }

  return {
    start(token) {
      const host: PhoneHost = {
        fetch: createPhoneFetch(o.apiUrl, token, o.fetch),
        go: (u) => void show(u, host),
        reload: () => void show(url, host),
        open,
        apiUrl: o.apiUrl,
      }
      ;(window as unknown as Record<string, unknown>)[HOOK] = (w: ShimWindow) =>
        installShim(w, host)
      void show(HOME, host)
    },
  }
}
