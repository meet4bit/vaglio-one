import { idToken } from './auth'
import { ApiError } from './errors'
import i18n from './i18n'

export { ApiError }

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = await idToken()
  const res = await fetch(`/api${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'Accept-Language': i18n.language,
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    let code = 'generic'
    let params = {}
    try {
      const data = await res.json()
      if (data?.detail?.code) {
        code = data.detail.code
        params = data.detail.params ?? {}
      } else if (res.status === 422) {
        code = 'validation_failed'
      }
    } catch {
      /* odpowiedź bez JSON */
    }
    throw new ApiError(res.status, code, params)
  }
  return (await res.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body ?? {}),
  del: <T>(path: string) => request<T>('DELETE', path),
}
