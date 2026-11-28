import { TUNNEL_HEADERS } from './live'

/** Запрос к страницам телефона `/m*` и `/m/api/*` от имени очков: абсолютный адрес + токен + заголовок ngrok. */
export type PhoneFetch = (path: string, init?: RequestInit) => Promise<Response>

/** Только телефонные пути: токен очков не уходит никуда больше. */
export const isPhonePath = (path: string): boolean => /^\/m([/?#]|$)/.test(path)

export function createPhoneFetch(
  apiUrl: string,
  token: string,
  doFetch: typeof fetch = (url, init) => fetch(url, init),
): PhoneFetch {
  return (path, init) => {
    if (!isPhonePath(path)) return Promise.reject(new Error('not_a_phone_path'))
    const headers = new Headers(init?.headers)
    for (const [k, v] of Object.entries(TUNNEL_HEADERS)) headers.set(k, v)
    headers.set('Authorization', `Bearer ${token}`)
    return doFetch(`${apiUrl}${path}`, { ...init, headers })
  }
}
