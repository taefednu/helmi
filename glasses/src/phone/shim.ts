import { z } from 'zod'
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

/**
 * Страница живёт в iframe с `sandbox="allow-scripts"` (без allow-same-origin): у неё чужой origin,
 * ни `parent`, ни токен ей недоступны, а мост симулятора/Even App не подключается к её окну заново
 * и не ломает ввод очков. Общение с плагином — только `postMessage` (источник проверяет плагин).
 */
const Msg = z.discriminatedUnion('helmi', [
  z.object({
    helmi: z.literal('fetch'),
    id: z.number(),
    url: z.string(),
    init: z.object({
      method: z.string().optional(),
      headers: z.array(z.tuple([z.string(), z.string()])),
      // строка, Blob/ArrayBuffer как есть или {form: [...]} — FormData не копируется через postMessage
      body: z.unknown().optional(),
    }),
  }),
  z.object({ helmi: z.literal('link'), href: z.string() }),
  z.object({ helmi: z.literal('go'), url: z.string() }),
  z.object({ helmi: z.literal('open'), url: z.string() }),
  z.object({ helmi: z.literal('reload') }),
  z.object({ helmi: z.literal('retry') }),
])

const Form = z.object({
  form: z.array(z.tuple([z.string(), z.union([z.string(), z.instanceof(Blob)])])),
})

const toBody = (b: unknown): BodyInit | undefined => {
  const f = Form.safeParse(b)
  if (f.success) {
    const fd = new FormData()
    for (const [k, v] of f.data.form) fd.append(k, v)
    return fd
  }
  return b == null ? undefined : (b as BodyInit)
}

const external = (href: string): boolean => /^(https?:)?\/\//.test(href) || href.startsWith('/')

/** В браузер уходят только http(s): страница не должна открывать произвольные схемы. */
const openSafe = (host: PhoneHost, url: string): void => {
  if (/^https?:\/\//.test(url)) host.open(url)
}

/**
 * Разбор сообщения от iframe. `reply` шлёт ответ в тот же iframe; `retry` — кнопка экрана ошибки.
 * Токен остаётся здесь: страница получает только ответы на свои запросы.
 */
export async function handleShimMessage(
  host: PhoneHost,
  data: unknown,
  reply: (m: unknown) => void,
  retry: () => void = () => undefined,
): Promise<void> {
  const m = Msg.safeParse(data)
  if (!m.success) return
  const d = m.data
  switch (d.helmi) {
    case 'fetch':
      try {
        const res = await host.fetch(d.url, {
          method: d.init.method,
          headers: d.init.headers,
          body: toBody(d.init.body),
        })
        reply({
          helmi: 'res',
          id: d.id,
          status: res.status,
          statusText: res.statusText,
          headers: [...res.headers.entries()],
          body: await res.arrayBuffer(),
        })
      } catch {
        reply({ helmi: 'res', id: d.id, error: true })
      }
      return
    case 'link':
      if (isPhonePath(d.href)) host.go(d.href)
      else if (d.href.startsWith('/google/')) host.google()
      else if (external(d.href)) {
        openSafe(host, d.href.startsWith('/') ? `${host.apiUrl}${d.href}` : d.href)
      }
      return
    case 'go':
      host.go(d.url)
      return
    case 'open':
      openSafe(host, d.url)
      return
    case 'reload':
      host.reload()
      return
    case 'retry':
      retry()
  }
}

/** Скрипт внутри iframe (`page-shim.js`): как есть, текстом в srcdoc. */
export { default as SHIM_SCRIPT } from './page-shim.js?raw'
