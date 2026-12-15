import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Brain, LayoutGrid, LogOut, PanelLeftClose, Pause, Play, RotateCw, X } from 'lucide-react'
import { toast } from 'sonner'

import { useAuth } from '@/contexts/AuthContext'
import { getApiErrorMessage } from '@/lib/api/client'
import { systemControlApi } from '@/lib/api/ops'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { cn } from '@/lib/utils'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from '@/components/ui/sidebar'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { SidebarHoverIcon, sidebarNavItemGroupClass } from './SidebarHoverIcon'
import { ThemeMenu } from './ThemeMenu'
import { buildNavItems, isPathActive } from './nav'

const LOGO_URL = `${import.meta.env.BASE_URL}logo.png`

export function AppSidebar() {
  const navigate = useNavigate()
  const location = useLocation()
  const { profile, logout } = useAuth()
  const { state, isMobile, toggleSidebar, setOpenMobile } = useSidebar()

  // 移动端抽屉里始终展示完整菜单，不沿用桌面的收起态
  const isCollapsed = !isMobile && state === 'collapsed'
  const items = useMemo(() => buildNavItems(), [])
  const username = profile?.username || '未登录'
  const initial = username.slice(0, 1).toUpperCase()
  const [navMode, setNavMode] = useState<'general' | 'ai'>('general')
  const [paused, setPaused] = useState(false)
  const [controlBusy, setControlBusy] = useState(false)
  const [restarting, setRestarting] = useState(false)
  const [confirmAction, setConfirmAction] = useState<'pause' | 'resume' | 'restart' | null>(null)
  const visibleItems = useMemo(
    () => items.filter((item) => (navMode === 'ai' ? item.section === 'ai' : item.section !== 'ai')),
    [items, navMode],
  )

  // 移动端点击导航后自动收起抽屉
  useEffect(() => {
    if (isMobile) setOpenMobile(false)
  }, [location.pathname, isMobile, setOpenMobile])

  useEffect(() => {
    const current = items.find((item) => isPathActive(location.pathname, item.path))
    if (current) setNavMode(current.section === 'ai' ? 'ai' : 'general')
  }, [items, location.pathname])

  useEffect(() => {
    let cancelled = false
    systemControlApi
      .state()
      .then((state) => {
        if (!cancelled) setPaused(state.paused)
      })
      .catch(() => {
        /* 控制状态读取失败不阻断侧栏 */
      })
    return () => {
      cancelled = true
    }
  }, [])

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  const applyPaused = async (next: boolean) => {
    setControlBusy(true)
    try {
      const result = next ? await systemControlApi.pause() : await systemControlApi.resume()
      setPaused(result.paused)
      toast.success(result.paused ? '已暂停 FxBot' : '已恢复 FxBot')
      setConfirmAction(null)
    } catch (error) {
      toast.error(getApiErrorMessage(error, next ? '暂停失败' : '恢复失败'))
    } finally {
      setControlBusy(false)
    }
  }

  const handleRestart = async () => {
    setControlBusy(true)
    try {
      await systemControlApi.restart()
      setConfirmAction(null)
      setRestarting(true)
      toast.info('正在重启 FxBot…')
      const started = Date.now()
      const timer = window.setInterval(async () => {
        try {
          const response = await fetch('/fxbot/health', { cache: 'no-store' })
          if (response.ok) {
            window.clearInterval(timer)
            window.location.reload()
            return
          }
        } catch {
          /* 服务重启中 */
        }
        if (Date.now() - started > 60_000) {
          window.clearInterval(timer)
          setRestarting(false)
          setControlBusy(false)
          toast.error('重启超时，请手动检查 FxBot 进程')
        }
      }, 1000)
    } catch (error) {
      setControlBusy(false)
      toast.error(getApiErrorMessage(error, '重启失败'))
    }
  }

  return (
    <>
    <Sidebar variant="floating" collapsible="icon" className="floating-sidebar">
      <SidebarHeader className={cn(isCollapsed ? 'items-center px-0 py-3' : 'p-3')}>
        <div
          className={cn(
            'flex w-full items-center',
            isCollapsed ? 'justify-center' : 'justify-between gap-2',
          )}
        >
          {isCollapsed ? (
            <button
              type="button"
              onClick={toggleSidebar}
              title="展开侧栏"
              aria-label="展开侧栏"
              className="flex h-7 w-7 items-center justify-center overflow-hidden rounded-full border-2 border-[#3b5bdb] bg-transparent transition-colors hover:bg-[#3b5bdb]/10"
            >
              <img src={LOGO_URL} alt="FxBot" className="h-full w-full rounded-full object-cover" />
            </button>
          ) : (
            <>
              <div className="flex min-w-0 items-center gap-3">
                <div className="flex h-7 w-7 shrink-0 items-center justify-center overflow-hidden rounded-full border-2 border-[#3b5bdb] bg-transparent">
                  <img src={LOGO_URL} alt="FxBot" className="h-full w-full rounded-full object-cover" />
                </div>
                <div className="flex min-w-0 flex-col">
                  <span className="truncate text-base font-bold leading-tight">FxBot</span>
                  <span className="truncate text-xs text-muted-foreground">控制台</span>
                </div>
              </div>
              {isMobile ? (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8 shrink-0"
                  onClick={() => setOpenMobile(false)}
                  title="关闭菜单"
                  aria-label="关闭菜单"
                >
                  <X className="h-4 w-4" />
                </Button>
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8 shrink-0 text-muted-foreground"
                  onClick={toggleSidebar}
                  title="收起侧栏"
                  aria-label="收起侧栏"
                >
                  <PanelLeftClose className="h-4 w-4" />
                </Button>
              )}
            </>
          )}
        </div>
      </SidebarHeader>

      <Separator className="mx-2 opacity-30" />

      {/* 常规 / AI 配置 菜单切换：与 gsuid_hub 一致，展开态用 TabButtonGroup 滑动胶囊，收起态显示图标按钮 */}
      {isCollapsed ? (
        <div className="flex flex-col items-center gap-1 py-2">
          {[
            { value: 'general' as const, icon: LayoutGrid, label: '常规' },
            { value: 'ai' as const, icon: Brain, label: 'AI 配置' },
          ].map((mode) => (
            <SidebarMenuButton
              key={mode.value}
              tooltip={mode.label}
              onClick={() => setNavMode(mode.value)}
              className={cn(
                sidebarNavItemGroupClass,
                'flex h-10 w-10 cursor-pointer items-center justify-center rounded-lg p-0 transition-all hover:bg-primary/10',
                navMode === mode.value && 'bg-primary/20 font-medium text-primary shadow-sm',
              )}
            >
              <SidebarHoverIcon icon={mode.icon} className="h-5 w-5" />
            </SidebarMenuButton>
          ))}
        </div>
      ) : (
        <div className="px-2 py-2">
          <TabButtonGroup
            value={navMode}
            onValueChange={(value) => setNavMode(value as 'general' | 'ai')}
            className="grid w-full grid-cols-2 [&>button]:gap-1 [&>button]:px-1.5"
            options={[
              { value: 'general', label: '常规', icon: <LayoutGrid className="h-4 w-4" /> },
              { value: 'ai', label: 'AI 配置', icon: <Brain className="h-4 w-4" /> },
            ]}
          />
        </div>
      )}

      <SidebarContent className={cn(isCollapsed ? 'px-1 py-1' : 'px-2 py-1')}>
        <SidebarGroup className={cn(isCollapsed && 'p-0')}>
          <SidebarGroupContent>
            <SidebarMenu>
              {visibleItems.map((item) => {
                const Icon = item.icon
                const active = isPathActive(location.pathname, item.path)
                return (
                  <SidebarMenuItem
                    key={item.id}
                    className={cn(isCollapsed && 'flex w-full justify-center')}
                  >
                    <SidebarMenuButton
                      asChild
                      isActive={active}
                      tooltip={item.label}
                      className={cn(
                        sidebarNavItemGroupClass,
                        'rounded-lg transition-all hover:bg-primary/10',
                        isCollapsed ? 'justify-center' : 'h-8 gap-2.5 px-2.5',
                      )}
                    >
                      <Link to={item.path} aria-current={active ? 'page' : undefined}>
                        <SidebarHoverIcon icon={Icon} className="h-4 w-4 shrink-0" />
                        {!isCollapsed && <span className="truncate">{item.label}</span>}
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                )
              })}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className={cn('gap-1', isCollapsed ? 'items-center px-0 py-3' : 'p-2.5')}>
        <Separator className="opacity-40" />
        <div
          className={cn(
            'flex items-center gap-3',
            isCollapsed ? 'w-full justify-center' : 'w-full px-1',
          )}
        >
          <Avatar className="h-8 w-8 ring-2 ring-primary/20">
            <AvatarFallback className="bg-primary/15 text-xs font-medium text-primary">
              {initial}
            </AvatarFallback>
          </Avatar>
          {!isCollapsed && (
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{username}</p>
              <p className="truncate text-xs text-muted-foreground">控制台账户</p>
            </div>
          )}
        </div>

        <Button
          variant="ghost"
          size={isCollapsed ? 'icon' : 'default'}
          onClick={() => setConfirmAction(paused ? 'resume' : 'pause')}
          disabled={controlBusy || restarting}
          title={paused ? '恢复 FxBot' : '暂停 FxBot'}
          className={cn(
            'text-muted-foreground',
            isCollapsed ? 'w-auto justify-center' : 'w-full justify-start gap-2',
          )}
        >
          {paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
          {!isCollapsed && <span>{paused ? '恢复 FxBot' : '暂停 FxBot'}</span>}
        </Button>

        <Button
          variant="ghost"
          size={isCollapsed ? 'icon' : 'default'}
          onClick={() => setConfirmAction('restart')}
          disabled={controlBusy || restarting}
          title="重启 FxBot"
          className={cn(
            'text-muted-foreground',
            isCollapsed ? 'w-auto justify-center' : 'w-full justify-start gap-2',
          )}
        >
          <RotateCw className={cn('h-4 w-4', restarting && 'animate-spin')} />
          {!isCollapsed && <span>{restarting ? '正在重启…' : '重启 FxBot'}</span>}
        </Button>

        <ThemeMenu collapsed={isCollapsed} />

        <Button
          variant="ghost"
          size={isCollapsed ? 'icon' : 'default'}
          onClick={handleLogout}
          title="退出登录"
          className={cn(
            'text-muted-foreground hover:bg-destructive/10 hover:text-destructive',
            isCollapsed ? 'w-auto justify-center' : 'w-full justify-start gap-2',
          )}
        >
          <LogOut className="h-4 w-4" />
          {!isCollapsed && <span>退出登录</span>}
        </Button>
      </SidebarFooter>
    </Sidebar>

    <AlertDialog
      open={confirmAction !== null}
      onOpenChange={(open) => {
        if (!open && !controlBusy) setConfirmAction(null)
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {confirmAction === 'pause'
              ? '暂停 FxBot？'
              : confirmAction === 'resume'
                ? '恢复 FxBot？'
                : '重启 FxBot？'}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {confirmAction === 'pause'
              ? '暂停后 Bot 不再处理消息，控制台仍可正常使用。'
              : confirmAction === 'resume'
                ? '恢复后 Bot 会继续接收并处理消息。'
                : '重启会短暂中断控制台和 Bot，正在进行的任务可能中断。'}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={controlBusy}>取消</AlertDialogCancel>
          <AlertDialogAction
            disabled={controlBusy}
            onClick={(event) => {
              event.preventDefault()
              if (confirmAction === 'restart') {
                void handleRestart()
              } else if (confirmAction !== null) {
                void applyPaused(confirmAction === 'pause')
              }
            }}
          >
            {controlBusy && <RotateCw className="mr-1 h-3.5 w-3.5 animate-spin" />}
            {confirmAction === 'pause'
              ? '确认暂停'
              : confirmAction === 'resume'
                ? '确认恢复'
                : '确认重启'}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    </>
  )
}
