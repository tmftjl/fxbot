import { Suspense, useEffect, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'

import { useTheme } from '@/contexts/ThemeContext'
import { SidebarInset, SidebarProvider, SidebarTrigger } from '@/components/ui/sidebar'
import { Toaster } from '@/components/ui/sonner'
import { findRouteLabel } from './nav'
import { AppSidebar } from './AppSidebar'
import { PageSpinner } from './PageSpinner'

const SIDEBAR_OPEN_STORAGE_KEY = 'fxbot_console_sidebar_open'

function readSidebarOpen(defaultCollapsed: boolean): boolean {
  try {
    const value = window.localStorage.getItem(SIDEBAR_OPEN_STORAGE_KEY)
    if (value === '1') return true
    if (value === '0') return false
  } catch {
    // 忽略存储不可用
  }
  return !defaultCollapsed
}

function writeSidebarOpen(open: boolean): void {
  try {
    window.localStorage.setItem(SIDEBAR_OPEN_STORAGE_KEY, open ? '1' : '0')
  } catch {
    // 忽略存储不可用
  }
}

/**
 * 控制台外壳：
 * - SidebarProvider 管理桌面展开/收起与移动端抽屉；
 * - 折叠状态写入 localStorage，刷新后保持；
 * - 主题偏好的「默认收起」变化时同步一次当前状态。
 */
export function AppLayout() {
  const { sidebarDefaultCollapsed } = useTheme()
  const location = useLocation()
  const [open, setOpen] = useState(() => readSidebarOpen(sidebarDefaultCollapsed))
  const preferenceRef = useRef(sidebarDefaultCollapsed)

  useEffect(() => {
    if (preferenceRef.current === sidebarDefaultCollapsed) return
    preferenceRef.current = sidebarDefaultCollapsed
    const next = !sidebarDefaultCollapsed
    setOpen(next)
    writeSidebarOpen(next)
  }, [sidebarDefaultCollapsed])

  const handleOpenChange = (next: boolean) => {
    setOpen(next)
    writeSidebarOpen(next)
  }

  return (
    <SidebarProvider
      open={open}
      onOpenChange={handleOpenChange}
      className="h-dvh min-h-0 overflow-hidden"
    >
      <div className="app-background" aria-hidden="true" />
      <AppSidebar />
      <SidebarInset className="flex h-full min-h-0 flex-col overflow-hidden bg-transparent">
        <header className="flex items-center gap-2 border-b border-border/50 bg-background/70 px-3 py-2 backdrop-blur-sm md:hidden">
          <SidebarTrigger />
          <span className="truncate text-sm font-medium">{findRouteLabel(location.pathname)}</span>
        </header>
        {/* SidebarInset 本身是 <main>，这里用 div 承担滚动，避免嵌套 main */}
        <div className="flex min-h-0 flex-1 flex-col overflow-auto">
          <div className="layout-page-inner">
            <Suspense fallback={<PageSpinner />}>
              <Outlet />
            </Suspense>
          </div>
        </div>
      </SidebarInset>
      <Toaster richColors closeButton />
    </SidebarProvider>
  )
}

export default AppLayout
