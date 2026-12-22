const KEY = 'automated.session'
const store = () => { try { return window.sessionStorage } catch { return null } }
let memory: string | null = null

export const session = {
  get: () => store()?.getItem(KEY) ?? memory,
  set: (token: string) => { memory = token; store()?.setItem(KEY, token) },
  clear: () => { memory = null; store()?.removeItem(KEY) },
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = session.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(`/api${path}`, { ...init, headers })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const detail = Array.isArray(body.detail)
      ? body.detail.map((d: { loc: string[]; msg: string }) => `${d.loc.at(-1)}: ${d.msg}`).join('; ')
      : body.detail
    if (res.status === 401 && token) { session.clear(); window.location.reload() }
    throw new ApiError(res.status, detail || `Request failed (${res.status})`)
  }
  return res
}

export async function api<T = any>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const init: RequestInit = { method }
  if (body instanceof FormData) init.body = body
  else if (body !== undefined) {
    init.body = JSON.stringify(body)
    init.headers = { 'Content-Type': 'application/json' }
  }
  return (await raw(path, init)).json()
}

export async function saveBlob(url: string, filename: string) {
  const blob = await (await raw(url.replace(/^\/api/, ''))).blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
}
