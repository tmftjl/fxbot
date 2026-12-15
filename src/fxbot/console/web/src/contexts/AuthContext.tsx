import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { authApi, type AuthProfile } from '@/lib/api/auth'
import { getApiErrorMessage, TOKEN_CHANGED_EVENT } from '@/lib/api/client'

export interface AuthContextValue {
  status: 'loading' | 'anonymous' | 'authenticated' | 'error'
  profile: AuthProfile | null
  error: Error | null
  refresh: () => Promise<void>
  login: (username: string, password: string) => Promise<void>
  changePassword: (oldPassword: string, newPassword: string) => Promise<void>
  logout: () => void
}

type AuthState = Pick<AuthContextValue, 'status' | 'profile' | 'error'>
const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading', profile: null, error: null })
  const pending = useRef<AbortController | null>(null)

  const refresh = useCallback(async () => {
    pending.current?.abort()
    if (!authApi.getToken()) {
      pending.current = null
      setState({ status: 'anonymous', profile: null, error: null })
      return
    }
    const controller = new AbortController()
    pending.current = controller
    setState({ status: 'loading', profile: null, error: null })
    try {
      const profile = await authApi.me(controller.signal)
      if (!controller.signal.aborted) setState({ status: 'authenticated', profile, error: null })
    } catch (error) {
      if (!controller.signal.aborted) {
        setState({
          status: 'error',
          profile: null,
          error: error instanceof Error ? error : new Error(getApiErrorMessage(error, '无法读取账户信息')),
        })
      }
    } finally {
      if (pending.current === controller) pending.current = null
    }
  }, [])

  useEffect(() => {
    const onTokenChanged = () => { void refresh() }
    window.addEventListener(TOKEN_CHANGED_EVENT, onTokenChanged)
    void refresh()
    return () => {
      window.removeEventListener(TOKEN_CHANGED_EVENT, onTokenChanged)
      pending.current?.abort()
    }
  }, [refresh])

  const login = async (username: string, password: string) => {
    const previousToken = authApi.getToken()
    const result = await authApi.login(username, password)
    if (result.token === previousToken) await refresh()
  }
  const changePassword = async (oldPassword: string, newPassword: string) => {
    const previousToken = authApi.getToken()
    const result = await authApi.changePassword(oldPassword, newPassword)
    if (result.token === previousToken) await refresh()
  }

  return (
    <AuthContext.Provider value={{ ...state, refresh, login, changePassword, logout: authApi.clearToken }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth 必须在 AuthProvider 内使用')
  return context
}
