import { Loader2, Pin, RefreshCw, Users } from 'lucide-react'
import type { MouseEvent } from 'react'

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { BotOpsSession } from '@/lib/api/botops'

interface SessionListProps {
  sessions: BotOpsSession[]
  activeKey: string
  loading: boolean
  loadingMore: boolean
  error: string
  hasMore: boolean
  onSelect: (session: BotOpsSession) => void
  onTogglePin: (session: BotOpsSession) => void
  onLoadMore: () => void
  onRetry: () => void
}

function initialOf(name: string, fallback: string): string {
  const text = (name || fallback || '?').trim()
  const cleaned = text.replace(/^[^\p{L}\p{N}]+/u, '')
  return (cleaned || text || '?').slice(0, 1).toUpperCase()
}

function shortTime(value: number): string {
  if (!value) return ''
  const date = new Date(value * 1000)
  const now = new Date()
  if (
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  ) {
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  }
  return date.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' })
}

export function SessionList({
  sessions,
  activeKey,
  loading,
  loadingMore,
  error,
  hasMore,
  onSelect,
  onTogglePin,
  onLoadMore,
  onRetry,
}: SessionListProps) {
  const pin = (event: MouseEvent, session: BotOpsSession) => {
    event.stopPropagation()
    event.preventDefault()
    onTogglePin(session)
  }

  if (loading && sessions.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center py-8 text-sm text-muted-foreground">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
        正在加载会话…
      </div>
    )
  }

  if (error && sessions.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-2 px-4 py-8 text-center text-sm text-muted-foreground">
        <p className="text-destructive">{error}</p>
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
          重试
        </Button>
      </div>
    )
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-1 overflow-y-auto pr-1">
        {sessions.length === 0 && !loading && (
          <div className="flex flex-col items-center justify-center gap-1 px-4 py-10 text-center text-sm text-muted-foreground">
            <Users className="mb-1 h-6 w-6 opacity-50" />
            <p>没有匹配的会话</p>
            <p className="text-xs">收到消息或刷新列表后会出现在这里</p>
          </div>
        )}
        {sessions.map((session) => {
          const active = session.key === activeKey
          return (
            <div
              key={session.key}
              role="button"
              tabIndex={0}
              onClick={() => onSelect(session)}
              onKeyDown={(event) => {
                if (event.target !== event.currentTarget) return
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  onSelect(session)
                }
              }}
              className={cn(
                'group/session flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 py-2 text-left transition-colors',
                active ? 'bg-primary/10 text-foreground' : 'hover:bg-muted/70',
              )}
            >
              <Avatar className="h-9 w-9 shrink-0 border border-border/40">
                {session.avatar && <AvatarImage src={session.avatar} alt={session.name} />}
                <AvatarFallback className="text-xs">
                  {initialOf(session.name, session.target_id)}
                </AvatarFallback>
              </Avatar>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1">
                  <span
                    className={cn(
                      'truncate text-sm',
                      session.pinned ? 'font-semibold' : 'font-medium',
                    )}
                  >
                    {session.name || session.target_id}
                  </span>
                  <span className="ml-auto shrink-0 text-2xs text-muted-foreground">
                    {shortTime(session.last_time)}
                  </span>
                </span>
                <span className="mt-0.5 flex items-center gap-1 text-2xs text-muted-foreground">
                  <span className="truncate">
                    {session.last_preview || `${session.kind === 'group' ? '群聊' : '私聊'} · ${session.target_id}`}
                  </span>
                </span>
              </span>
              <button
                type="button"
                aria-label={session.pinned ? '取消置顶' : '置顶会话'}
                title={session.pinned ? '取消置顶' : '置顶会话'}
                className={cn(
                  'inline-flex h-6 w-6 shrink-0 items-center justify-center rounded transition-colors',
                  session.pinned
                    ? 'bg-primary/10 text-primary'
                    : 'text-muted-foreground opacity-100 hover:bg-muted lg:opacity-0 lg:group-hover/session:opacity-100',
                )}
                onClick={(event) => pin(event, session)}
              >
                <Pin className={cn('h-3.5 w-3.5', session.pinned && 'fill-current')} />
              </button>
            </div>
          )
        })}
        {loadingMore && (
          <div className="flex items-center justify-center py-2 text-xs text-muted-foreground">
            <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
            加载更多…
          </div>
        )}
        {!loadingMore && hasMore && (
          <Button variant="ghost" size="sm" className="w-full text-xs" onClick={onLoadMore}>
            加载更多会话
          </Button>
        )}
      </div>
      {error && sessions.length > 0 && (
        <button
          type="button"
          className="mt-1 shrink-0 rounded-md bg-destructive/10 px-2 py-1 text-left text-2xs text-destructive"
          onClick={onRetry}
        >
          {error} · 点击重试
        </button>
      )}
    </div>
  )
}
