import {
  BarChart3,
  Bot,
  Brain,
  Cpu,
  Database,
  GraduationCap,
  HardDrive,
  Home,
  LayoutDashboard,
  type LucideIcon,
  MessageSquareReply,
  MessagesSquare,
  Plug,
  ScrollText,
  Settings2,
  SlidersHorizontal,
  Terminal,
  TrendingUp,
  UserRound,
  Wallet,
} from 'lucide-react'

import { CONSOLE_ROUTES, CONSOLE_SECTIONS } from '@/router/routes'

export interface NavItem {
  id: string
  label: string
  path: string
  section: string
  icon: LucideIcon
}

export interface NavSection {
  id: string
  label: string
  items: NavItem[]
}

/** 图标按路由 id 映射；路由本身完全来自 `@/router/routes`，不在此重复声明。 */
const ROUTE_ICONS: Record<string, LucideIcon> = {
  home: Home,
  dashboard: LayoutDashboard,
  botops: MessagesSquare,
  adapters: Plug,
  config: Settings2,
  logs: ScrollText,
  stats: BarChart3,
  cache: HardDrive,
  providers: Cpu,
  personas: UserRound,
  'chat-settings': SlidersHorizontal,
  'chat-reply': MessageSquareReply,
  'model-usage': TrendingUp,
  learning: GraduationCap,
  amemorix: Brain,
  'local-chat': Terminal,
  membership: Wallet,
  database: Database,
}

const FALLBACK_ICON = Bot

/** 平铺导航：顺序直接来自共享路由表，登录页不进入侧栏。 */
export function buildNavItems(): NavItem[] {
  return CONSOLE_ROUTES.filter((route) => route.id !== 'login').map<NavItem>((route) => ({
    id: route.id,
    label: route.label,
    path: route.path,
    section: route.section,
    icon: ROUTE_ICONS[route.id] ?? FALLBACK_ICON,
  }))
}

/**
 * 由共享路由元数据构建中文导航：
 * - 读取 `CONSOLE_SECTIONS` 的顺序；
 * - 按 `route.section` 分组，登录页（框架）不进入侧栏；
 * - 空分组自动省略。
 */
export function buildNavSections(): NavSection[] {
  return CONSOLE_SECTIONS.flatMap((section) => {
    const items = CONSOLE_ROUTES.filter(
      (route) => route.section === section.id && route.id !== 'login',
    ).map<NavItem>((route) => ({
      id: route.id,
      label: route.label,
      path: route.path,
      section: route.section,
      icon: ROUTE_ICONS[route.id] ?? FALLBACK_ICON,
    }))
    return items.length > 0 ? [{ id: section.id, label: section.label, items }] : []
  })
}

/** 路由高亮：精确匹配或子路径匹配，避免 `/stats` 误命中 `/stats-foo`。 */
export function isPathActive(pathname: string, path: string): boolean {
  if (pathname === path) return true
  return pathname.startsWith(path.endsWith('/') ? path : `${path}/`)
}

export function findRouteLabel(pathname: string): string {
  const match = CONSOLE_ROUTES.find((route) => isPathActive(pathname, route.path))
  return match?.label ?? 'FxBot 控制台'
}
