import { api, clearToken, getToken, setToken } from './client'

export interface AuthProfile {
  username: string
  must_change_password: boolean
}

export interface LoginResult extends AuthProfile {
  token: string
}

export const authApi = {
  importUrlToken(): void {
    const url = new URL(window.location.href)
    const token = url.searchParams.get('token')
    if (token) setToken(token)
    if (url.searchParams.has('token')) {
      url.searchParams.delete('token')
      window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`)
    }
  },
  async login(username: string, password: string): Promise<LoginResult> {
    const result = await api.post<LoginResult>('/auth/login', { username, password }, { authRedirect: false })
    setToken(result.token)
    return result
  },
  me: (signal?: AbortSignal) => api.get<AuthProfile>('/auth/me', { signal }),
  async changePassword(oldPassword: string, newPassword: string): Promise<LoginResult> {
    const result = await api.put<LoginResult>('/auth/password', {
      old_password: oldPassword,
      new_password: newPassword,
    })
    setToken(result.token)
    return result
  },
  getToken,
  clearToken,
}
