export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

type UnauthorizedHandler = () => void
let onUnauthorized: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(fn: UnauthorizedHandler): void {
  onUnauthorized = fn
}

export function getStoredToken(): string {
  return localStorage.getItem('muse_access_token') || ''
}

export function setStoredToken(token: string): void {
  if (token) {
    localStorage.setItem('muse_access_token', token)
  } else {
    localStorage.removeItem('muse_access_token')
  }
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  const token = getStoredToken()
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const res = await fetch(path, { ...init, headers })
  let payload: Record<string, unknown> = {}
  try {
    payload = (await res.json()) as Record<string, unknown>
  } catch {
    payload = {}
  }

  if (res.status === 401) {
    if (onUnauthorized && !path.startsWith('/api/auth/login')) {
      onUnauthorized()
    }
    throw new ApiError(String(payload.detail || '登录状态已过期，请重新登录'), 401)
  }
  if (!res.ok) {
    throw new ApiError(String(payload.detail || `请求失败 (${res.status})`), res.status)
  }
  return payload.data as T
}
