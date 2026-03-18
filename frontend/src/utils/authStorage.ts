import type { StoredAuthState, TokenPair } from '@/types/chat'

const STORAGE_KEY = 'jianchat.auth'

const emptyState: StoredAuthState = {
  accessToken: null,
  refreshToken: null,
  accessTokenExpiresAt: null,
  user: null,
}

export function loadAuthState(): StoredAuthState {
  const raw = localStorage.getItem(STORAGE_KEY)
  if (!raw) {
    return { ...emptyState }
  }

  try {
    return { ...emptyState, ...JSON.parse(raw) }
  } catch {
    return { ...emptyState }
  }
}

export function saveAuthState(payload: Partial<StoredAuthState>): StoredAuthState {
  const nextState = { ...loadAuthState(), ...payload }
  localStorage.setItem(STORAGE_KEY, JSON.stringify(nextState))
  return nextState
}

export function storeTokenPair(payload: TokenPair): StoredAuthState {
  return saveAuthState({
    accessToken: payload.access_token,
    refreshToken: payload.refresh_token,
    accessTokenExpiresAt: payload.access_token_expires_at,
    user: payload.user,
  })
}

export function clearAuthState(): StoredAuthState {
  localStorage.removeItem(STORAGE_KEY)
  return { ...emptyState }
}
