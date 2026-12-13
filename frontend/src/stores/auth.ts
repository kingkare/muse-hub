import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '@/api/endpoints'
import { getStoredToken, setStoredToken, setUnauthorizedHandler } from '@/api/client'
import type { UserOut } from '@/types/muse'

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string>(getStoredToken())
  const user = ref<UserOut | null>(null)
  const initialized = ref(false)

  function logout() {
    token.value = ''
    user.value = null
    setStoredToken('')
  }

  setUnauthorizedHandler(() => {
    logout()
  })

  async function restore() {
    if (!token.value) {
      initialized.value = true
      return
    }
    try {
      user.value = await authApi.me()
    } catch {
      logout()
    } finally {
      initialized.value = true
    }
  }

  function applySession(data: { access_token: string; user: UserOut }) {
    token.value = data.access_token
    user.value = data.user
    setStoredToken(data.access_token)
  }

  async function login(username: string, password: string) {
    const data = await authApi.login(username, password)
    applySession(data)
  }

  async function register(username: string, password: string, inviteCode: string) {
    const data = await authApi.register(username, password, inviteCode)
    applySession(data)
  }

  return { token, user, initialized, restore, login, register, logout }
})
