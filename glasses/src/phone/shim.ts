import { isPhonePath, type PhoneFetch } from '../api/phone'

/** Что плагин даёт странице `/m`, показанной у него в iframe. */
export interface PhoneHost {
  fetch: PhoneFetch
  go(url: string): void
  reload(): void
  /** Внешний адрес (браузер): Google и прочее вне `/m`. */
  open(url: string): void
  /** Вход в Google: системный браузер по одноразовой ссылке с бэкенда. */
  google(): void
  apiUrl: string
}

/** Минимум окна iframe, который трогает шим (в тестах подставляется пустышка). */
export interface ShimWindow {
  fetch: (input: unknown, init?: RequestInit) => Promise<Response>
  helmi?: unknown
  document: { addEventListener(type: 'click' | 'submit', cb: (e: Event) => void): void }
}

const external = (href: string): boolean => /^(https?:)?\/\//.test(href) || href.startsWith('/')

/**
 * Ставится в окно страницы до её скриптов: относительный fetch идёт через плагин (с токеном),
 * клики по ссылкам и отправка форм — навигация плагина, `window.helmi` — для go/reload в скриптах страниц.
 */
export function installShim(win: ShimWindow, host: PhoneHost): void {
  const pageFetch = win.fetch.bind(win)
  win.fetch = (input, init) =>
    typeof input === 'string' && input.startsWith('/')
      ? host.fetch(input, init)
      : pageFetch(input, init)
  win.helmi = {
    go: (u: string) => host.go(u),
    reload: () => host.reload(),
    open: (u: string) => host.open(u),
  }
  win.document.addEventListener('click', (e) => {
    const a = (e.target as Element | null)?.closest?.('a[href]')
    const href = a?.getAttribute('href')
    if (!href || e.defaultPrevented) return
    if (href.startsWith('#')) {
      e.preventDefault() // с <base> такая ссылка увела бы iframe на корень бэкенда; обработчики страницы сработают сами
    } else if (isPhonePath(href)) {
      e.preventDefault()
      host.go(href)
    } else if (href.startsWith('/google/')) {
      e.preventDefault()
      host.google()
    } else if (external(href)) {
      e.preventDefault()
      host.open(href.startsWith('/') ? `${host.apiUrl}${href}` : href)
    }
  })
  // Страницы шлют данные скриптом; нативная отправка уводила бы iframe с about:srcdoc.
  win.document.addEventListener('submit', (e) => e.preventDefault())
}
