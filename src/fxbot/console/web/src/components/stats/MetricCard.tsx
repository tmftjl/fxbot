import type { ReactNode } from 'react'

import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

export type MetricTone = 'default' | 'success' | 'warning' | 'danger' | 'info'

const TONE_CLASS: Record<MetricTone, string> = {
  default: 'text-foreground',
  success: 'text-emerald-600 dark:text-emerald-400',
  warning: 'text-amber-600 dark:text-amber-400',
  danger: 'text-destructive',
  info: 'text-sky-600 dark:text-sky-400',
}

export interface MetricCardProps {
  label: string
  value: ReactNode
  hint?: ReactNode
  /** 数据来源，例如 /stats/overview。 */
  source?: string
  /** 统计口径说明。 */
  caliber?: string
  tone?: MetricTone
  icon?: ReactNode
  loading?: boolean
  className?: string
}

export function MetricCard({
  label,
  value,
  hint,
  tone = 'default',
  icon,
  loading = false,
  className,
}: MetricCardProps) {
  return (
    <Card className={cn('flex flex-col bg-card/70', className)}>
      <CardContent className="flex flex-1 flex-col justify-center space-y-1.5 p-4 sm:p-4">
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-medium text-muted-foreground">{label}</span>
          {icon ? <span className="text-muted-foreground/80">{icon}</span> : null}
        </div>
        {loading ? (
          <Skeleton className="h-8 w-24" />
        ) : (
          <div className={cn('text-2xl font-semibold tabular-nums tracking-tight', TONE_CLASS[tone])}>
            {value}
          </div>
        )}
        {hint ? <div className="text-xs leading-relaxed text-muted-foreground">{hint}</div> : null}
      </CardContent>
    </Card>
  )
}
