import type { StoredAuthState, TokenPair } from '@/types/chat'
import { clearAuthState, loadAuthState, storeTokenPair } from '@/utils/authStorage'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api'

let refreshPromise: Promise<StoredAuthState | null> | null = null

function buildUrl(path: string) {
  return `${API_BASE_URL}${path}`
}

async function parseError(response: Response) {
  try {
    const payload = await response.json()
    return new Error(payload.detail || payload.message || `Request failed: ${response.status}`)
  } catch {
    return new Error(`Request failed: ${response.status}`)
  }
}

async function refreshAccessToken() {
  const authState = loadAuthState()
  if (!authState.refreshToken) {
    return null
  }

  if (!refreshPromise) {
    refreshPromise = (async () => {
      const response = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: authState.refreshToken }),
      })

      if (!response.ok) {
        clearAuthState()
        return null
      }

      const payload = (await response.json()) as TokenPair
      return storeTokenPair(payload)
    })().finally(() => {
      refreshPromise = null
    })
  }

  return refreshPromise
}

async function authorizedFetch(path: string, init: RequestInit = {}, retry = true) {
  const authState = loadAuthState()
  const headers = new Headers(init.headers || {})

  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (authState.accessToken) {
    headers.set('Authorization', `Bearer ${authState.accessToken}`)
  }

  const response = await fetch(buildUrl(path), { ...init, headers })

  if (response.status === 401 && retry && authState.refreshToken && !path.startsWith('/auth/')) {
    const refreshed = await refreshAccessToken()
    if (!refreshed?.accessToken) {
      throw new Error('Login expired')
    }
    return authorizedFetch(path, init, false)
  }

  return response
}

export async function apiRequest<T>(path: string, init: RequestInit = {}) {
  const response = await authorizedFetch(path, init)
  if (!response.ok) {
    throw await parseError(response)
  }

  return (await response.json()) as T
}

export async function streamRequest(
  path: string,
  payload: Record<string, unknown>,
  options: {
    signal?: AbortSignal
    onEvent: (event: string, data: any) => void
  },
) {
  const body = JSON.stringify(payload)
  const response = await authorizedFetch(
    path,
    {
      method: 'POST',
      body,
      signal: options.signal,
    },
    true,
  )

  if (!response.ok) {
    throw await parseError(response)
  }

  if (!response.body) {
    throw new Error('Streaming not supported by this browser')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) {
      break
    }

    buffer += decoder.decode(value, { stream: true })

    while (buffer.includes('\n\n')) {
      const delimiterIndex = buffer.indexOf('\n\n')
      const rawEvent = buffer.slice(0, delimiterIndex)
      buffer = buffer.slice(delimiterIndex + 2)

      if (!rawEvent.trim()) {
        continue
      }

      let eventName = 'message'
      const dataLines: string[] = []

      for (const line of rawEvent.split(/\r?\n/)) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim())
        }
      }

      const rawData = dataLines.join('\n')
      const parsed = rawData ? JSON.parse(rawData) : null
      options.onEvent(eventName, parsed)
    }
  }
}
