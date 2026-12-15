import { Check, Monitor, Moon, PanelLeft, Sun, SunMoon } from 'lucide-react'
import { useState } from 'react'

import { useTheme, type AccentColor, type ThemeMode, type ThemeStyle } from '@/contexts/ThemeContext'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

const COLOR_OPTIONS: Array<{ value: AccentColor; label: string; swatch: string }> = [
  { value: 'rose', label: '玫红', swatch: 'hsl(333 71% 50%)' },
  { value: 'blue', label: '海蓝', swatch: 'hsl(217 91% 55%)' },
  { value: 'cyan', label: '青色', swatch: 'hsl(189 94% 38%)' },
  { value: 'emerald', label: '翠绿', swatch: 'hsl(160 84% 38%)' },
  { value: 'violet', label: '紫罗兰', swatch: 'hsl(262 83% 58%)' },
  { value: 'orange', label: '暖橙', swatch: 'hsl(24 95% 53%)' },
]

const THEME_OPTIONS: Array<{ value: ThemeMode; label: string; icon: typeof Sun }> = [
  { value: 'light', label: '浅色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
  { value: 'system', label: '跟随系统', icon: Monitor },
]

interface ThemeMenuProps {
  collapsed?: boolean
  className?: string
}

/**
 * 主题设置入口：light / dark / system + 侧栏默认收起。
 * 偏好持久化在 localStorage `fxbot_console_theme`，不调用后端主题 API。
 */
export function ThemeMenu({ collapsed = false, className }: ThemeMenuProps) {
  const { theme, setTheme, style, setStyle, color, setColor, effectsEnabled, setEffectsEnabled, backgroundImage, setBackgroundImage,
    sidebarDefaultCollapsed, setSidebarDefaultCollapsed } = useTheme()
  const [backgroundOpen, setBackgroundOpen] = useState(false)
  const [backgroundDraft, setBackgroundDraft] = useState('')
  const [backgroundError, setBackgroundError] = useState('')

  return (
    <>
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size={collapsed ? 'icon' : 'default'}
          title="主题与外观"
          className={cn(
            'text-muted-foreground hover:bg-primary/10 hover:text-foreground',
            collapsed ? 'w-auto justify-center' : 'w-full justify-start gap-2',
            className,
          )}
        >
          <SunMoon className="h-4 w-4" />
          {!collapsed && <span>主题与外观</span>}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" side={collapsed ? 'right' : 'top'} className="w-52">
        <DropdownMenuLabel>主题</DropdownMenuLabel>
        {THEME_OPTIONS.map((option) => {
          const Icon = option.icon
          return (
            <DropdownMenuItem
              key={option.value}
              onClick={() => setTheme(option.value)}
              className="gap-2"
            >
              <Icon className="h-4 w-4" />
              <span className="flex-1">{option.label}</span>
              {theme === option.value && <Check className="h-4 w-4 text-primary" />}
            </DropdownMenuItem>
          )
        })}
        <DropdownMenuSeparator />
        <DropdownMenuLabel>主题色</DropdownMenuLabel>
        <div className="flex flex-wrap items-center gap-1.5 px-2 py-1.5">
          {COLOR_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              title={option.label}
              aria-label={`主题色：${option.label}`}
              aria-pressed={color === option.value}
              onClick={() => setColor(option.value)}
              className={cn(
                'flex h-6 w-6 items-center justify-center rounded-full border border-black/10 transition-transform hover:scale-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                color === option.value && 'ring-2 ring-ring ring-offset-2 ring-offset-popover',
              )}
              style={{ backgroundColor: option.swatch }}
            >
              {color === option.value && <Check className="h-3.5 w-3.5 text-white" />}
            </button>
          ))}
        </div>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>表面样式</DropdownMenuLabel>
        {([
          ['solid', '纯色'], ['glassmorphism', '毛玻璃'], ['luminous', '光感玻璃'], ['liquid', '液态玻璃'],
        ] as Array<[ThemeStyle, string]>).map(([value, label]) => (
          <DropdownMenuItem key={value} onClick={() => setStyle(value)} disabled={!effectsEnabled}>
            <span className="flex-1">{label}</span>
            {style === value && <Check className="h-4 w-4" />}
          </DropdownMenuItem>
        ))}
        <DropdownMenuCheckboxItem checked={effectsEnabled} onCheckedChange={(value) => setEffectsEnabled(Boolean(value))}>
          启用背景与玻璃特效
        </DropdownMenuCheckboxItem>
        <DropdownMenuItem onSelect={() => {
          setBackgroundDraft(backgroundImage)
          setBackgroundError('')
          setBackgroundOpen(true)
        }}>设置背景图片</DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuCheckboxItem
          checked={sidebarDefaultCollapsed}
          onCheckedChange={(checked) => setSidebarDefaultCollapsed(Boolean(checked))}
        >
          <PanelLeft className="mr-2 h-4 w-4" />
          默认收起侧栏
        </DropdownMenuCheckboxItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <Dialog open={backgroundOpen} onOpenChange={setBackgroundOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>背景图片</DialogTitle>
          <DialogDescription>输入 HTTP(S) 图片地址，留空恢复当前主题的默认背景。</DialogDescription>
        </DialogHeader>
        <Input aria-label="背景图片地址" value={backgroundDraft} onChange={(event) => setBackgroundDraft(event.target.value)} />
        {backgroundError && <p className="text-sm text-destructive">{backgroundError}</p>}
        <DialogFooter>
          <Button onClick={() => {
            try { setBackgroundImage(backgroundDraft.trim()); setBackgroundOpen(false) }
            catch { setBackgroundError('请输入有效的 HTTP(S) 图片地址') }
          }}>保存</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    </>
  )
}
