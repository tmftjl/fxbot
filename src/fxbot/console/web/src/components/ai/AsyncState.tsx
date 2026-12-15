import type { ReactNode } from 'react'
import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

export function LoadingBlock({ label = '正在加载…', rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div className="space-y-3 py-4" role="status" aria-label={label}>
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        {label}
      </div>
      {Array.from({ length: rows }).map((_, index) => (
        <Skeleton key={index} className="h-9 w-full" />
      ))}
    </div>
  )
}

interface ErrorBlockProps {
  message: string
  title?: string
  onRetry?: () => void
  retrying?: boolean
}

export function ErrorBlock({ message, title = '加载失败', onRetry, retrying }: ErrorBlockProps) {
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="space-y-3">
        <p>{message}</p>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry} disabled={retrying}>
            <RefreshCw className={retrying ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
            重试
          </Button>
        )}
      </AlertDescription>
    </Alert>
  )
}

interface EmptyBlockProps {
  title: string
  description?: ReactNode
  icon?: ReactNode
  action?: ReactNode
}

export function EmptyBlock({ title, description, icon, action }: EmptyBlockProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed bg-card/40 px-6 py-12 text-center">
      <div className="mb-1 text-muted-foreground">{icon ?? <Inbox className="h-8 w-8" />}</div>
      <h3 className="text-base font-semibold">{title}</h3>
      {description && <div className="max-w-xl text-sm text-muted-foreground">{description}</div>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  )
}

export function InlineSpinner({ label = '处理中…' }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-muted-foreground">
      <Loader2 className="h-3.5 w-3.5 animate-spin" />
      {label}
    </span>
  )
}
