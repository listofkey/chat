import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { apiRequest } from '@/api/client'
import type { StoredAuthState, TokenPair, UserProfile } from '@/types/chat'
import { clearAuthState, loadAuthState, saveAuthState, storeTokenPair } from '@/utils/authStorage'

interface AuthPayload {
  email: string
  password: string
  display_name?: string
}

export const useAuthStore = defineStore('auth', () => {
  const accessToken = ref<string | null>(null)
  const refreshToken = ref<string | null>(null)
  const accessTokenExpiresAt = ref<string | null>(null)
  const user = ref<UserProfile | null>(null)

  function hydrate(state?: StoredAuthState) {
    const nextState = state || loadAuthState()
    accessToken.value = nextState.accessToken
    refreshToken.value = nextState.refreshToken
    accessTokenExpiresAt.value = nextState.accessTokenExpiresAt
    user.value = nextState.user
  }

  function applyTokenPair(payload: TokenPair) {
    const nextState = storeTokenPair(payload)
    hydrate(nextState)
  }

  async function login(payload: AuthPayload) {
    const response = await apiRequest<TokenPair>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    applyTokenPair(response)
  }

  async function register(payload: AuthPayload) {
    const response = await apiRequest<TokenPair>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    applyTokenPair(response)
  }

  async function fetchMe() {
    const profile = await apiRequest<UserProfile>('/auth/me')
    user.value = profile
    saveAuthState({ user: profile })
    return profile
  }

  async function logout() {
    const token = refreshToken.value
    try {
      if (token) {
        await apiRequest('/auth/logout', {
          method: 'POST',
          body: JSON.stringify({ refresh_token: token }),
        })
      }
    } catch {
      // Ignore logout API failures and still clear local state.
    }

    hydrate(clearAuthState())
  }

  const isAuthenticated = computed(() => Boolean(accessToken.value && refreshToken.value && user.value))
  const displayName = computed(() => user.value?.display_name || user.value?.email || 'Guest')

  hydrate()

  return {
    accessToken,
    refreshToken,
    accessTokenExpiresAt,
    user,
    isAuthenticated,
    displayName,
    hydrate,
    login,
    register,
    fetchMe,
    logout,
  }
})
