import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

export type ThemeMode = 'light' | 'dark' | 'system'
export type ResolvedTheme = 'light' | 'dark'
export type ThemeStyle = 'solid' | 'glassmorphism' | 'luminous' | 'liquid'
export type AccentColor = 'rose' | 'blue' | 'cyan' | 'emerald' | 'violet' | 'orange'

export const THEME_STORAGE_KEY = 'fxbot_console_theme'

interface StoredPreference {
  theme: ThemeMode
  style: ThemeStyle
  color: AccentColor
  effectsEnabled: boolean
  backgroundImage: string
  sidebarDefaultCollapsed: boolean
}

export interface ThemeContextValue {
  style: ThemeStyle
  setStyle: (style: ThemeStyle) => void
  color: AccentColor
  setColor: (color: AccentColor) => void
  effectsEnabled: boolean
  setEffectsEnabled: (enabled: boolean) => void
  backgroundImage: string
  setBackgroundImage: (url: string) => void
  /** 用户选择的主题偏好 */
  theme: ThemeMode
  /** 实际生效的主题（system 会解析为 light/dark） */
  resolvedTheme: ResolvedTheme
  setTheme: (theme: ThemeMode) => void
  /** 首次进入控制台时侧栏是否默认收起 */
  sidebarDefaultCollapsed: boolean
  setSidebarDefaultCollapsed: (collapsed: boolean) => void
  toggleSidebarDefaultCollapsed: () => void
}

const ThemeContext = createContext<ThemeContextValue | null>(null)

function isThemeMode(value: unknown): value is ThemeMode {
  return value === 'light' || value === 'dark' || value === 'system'
}

function systemPrefersDark(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

function readPreference(): StoredPreference {
  const fallback: StoredPreference = {
    theme: 'system', style: 'solid', color: 'blue', effectsEnabled: true, backgroundImage: '', sidebarDefaultCollapsed: false,
  }
  if (typeof window === 'undefined') return fallback
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY)
    if (!raw) return fallback
    // 兼容早期只存一个主题字符串的格式
    if (isThemeMode(raw)) return { ...fallback, theme: raw }
    const parsed = JSON.parse(raw) as Partial<StoredPreference>
    return {
      theme: isThemeMode(parsed.theme) ? parsed.theme : fallback.theme,
      style: ['solid', 'glassmorphism', 'luminous', 'liquid'].includes(parsed.style ?? '') ? parsed.style! : 'solid',
      color: ['rose', 'blue', 'cyan', 'emerald', 'violet', 'orange'].includes(parsed.color ?? '') ? parsed.color! : 'blue',
      effectsEnabled: parsed.effectsEnabled !== false,
      backgroundImage: typeof parsed.backgroundImage === 'string' ? parsed.backgroundImage : '',
      sidebarDefaultCollapsed:
        typeof parsed.sidebarDefaultCollapsed === 'boolean'
          ? parsed.sidebarDefaultCollapsed
          : fallback.sidebarDefaultCollapsed,
    }
  } catch {
    return fallback
  }
}

function applyTheme(resolved: ResolvedTheme): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.classList.toggle('dark', resolved === 'dark')
  root.style.colorScheme = resolved
}

const noop = () => undefined

// Provider 未接入时的兜底值：组件不会崩，但主题不会被持久化。
const fallbackValue: ThemeContextValue = {
  style: 'solid', setStyle: noop,
  color: 'blue', setColor: noop,
  effectsEnabled: true, setEffectsEnabled: noop,
  backgroundImage: '', setBackgroundImage: noop,
  theme: 'system',
  resolvedTheme: systemPrefersDark() ? 'dark' : 'light',
  setTheme: noop,
  sidebarDefaultCollapsed: false,
  setSidebarDefaultCollapsed: noop,
  toggleSidebarDefaultCollapsed: noop,
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreference] = useState<StoredPreference>(readPreference)
  const [systemDark, setSystemDark] = useState<boolean>(systemPrefersDark)

  useEffect(() => {
    if (!window.matchMedia) return
    const mql = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = (event: MediaQueryListEvent) => setSystemDark(event.matches)
    mql.addEventListener('change', onChange)
    setSystemDark(mql.matches)
    return () => mql.removeEventListener('change', onChange)
  }, [])

  const resolvedTheme: ResolvedTheme =
    preference.theme === 'system' ? (systemDark ? 'dark' : 'light') : preference.theme

  useEffect(() => {
    applyTheme(resolvedTheme)
    const root = document.documentElement
    root.dataset.style = preference.effectsEnabled ? preference.style : 'solid'
    root.dataset.color = preference.color
    root.style.setProperty('--theme-wallpaper', preference.effectsEnabled && preference.backgroundImage ? `url(${JSON.stringify(preference.backgroundImage)})` : 'none')
  }, [resolvedTheme, preference.style, preference.color, preference.effectsEnabled, preference.backgroundImage])

  const setStyle = useCallback((style: ThemeStyle) => setPreference((prev) => ({ ...prev, style })), [])
  const setColor = useCallback((color: AccentColor) => setPreference((prev) => ({ ...prev, color })), [])
  const setEffectsEnabled = useCallback((effectsEnabled: boolean) => setPreference((prev) => ({ ...prev, effectsEnabled })), [])
  const setBackgroundImage = useCallback((backgroundImage: string) => {
    if (backgroundImage) {
      const url = new URL(backgroundImage)
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
        throw new Error('背景地址必须使用不含凭证的 HTTP(S) URL')
      }
    }
    setPreference((prev) => ({ ...prev, backgroundImage }))
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, JSON.stringify(preference))
    } catch {
      // localStorage 不可用时忽略，主题仍在当前会话生效
    }
  }, [preference])

  const setTheme = useCallback((theme: ThemeMode) => {
    setPreference((prev) => ({ ...prev, theme }))
  }, [])

  const setSidebarDefaultCollapsed = useCallback((collapsed: boolean) => {
    setPreference((prev) => ({ ...prev, sidebarDefaultCollapsed: collapsed }))
  }, [])

  const toggleSidebarDefaultCollapsed = useCallback(() => {
    setPreference((prev) => ({
      ...prev,
      sidebarDefaultCollapsed: !prev.sidebarDefaultCollapsed,
    }))
  }, [])

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme: preference.theme,
      style: preference.effectsEnabled ? preference.style : 'solid',
      color: preference.color, setColor,
      setStyle, effectsEnabled: preference.effectsEnabled, setEffectsEnabled,
      backgroundImage: preference.backgroundImage, setBackgroundImage,
      resolvedTheme,
      setTheme,
      sidebarDefaultCollapsed: preference.sidebarDefaultCollapsed,
      setSidebarDefaultCollapsed,
      toggleSidebarDefaultCollapsed,
    }),
    [
      preference.theme,
      preference.style, preference.color, preference.effectsEnabled, preference.backgroundImage,
      setColor, setStyle, setEffectsEnabled, setBackgroundImage,
      preference.sidebarDefaultCollapsed,
      resolvedTheme,
      setTheme,
      setSidebarDefaultCollapsed,
      toggleSidebarDefaultCollapsed,
    ],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext) ?? fallbackValue
}

/** 供基础 UI 控件安全读取主题风格：脱离 ThemeProvider（如单元测试）时返回 null 而不抛错。 */
export function useOptionalThemeStyle(): { style: ThemeStyle } | null {
  const context = useContext(ThemeContext)
  const style = context?.style
  return useMemo(() => (style ? { style } : null), [style])
}
