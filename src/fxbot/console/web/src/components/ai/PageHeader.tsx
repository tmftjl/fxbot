import type { ReactNode } from 'react'

import { headerActionRowClass } from '@/components/layout/PinnedPage'

interface AiPageHeaderProps {
  title: string
  subtitle?: ReactNode
  actions?: ReactNode
}

/** AI 页面统一的标题区：标题、说明与右侧操作按钮。 */
export function AiPageHeader({ title, subtitle, actions }: AiPageHeaderProps) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <h1 className="truncate text-2xl font-bold tracking-tight">{title}</h1>
        {subtitle && <div className="mt-1 text-sm text-muted-foreground">{subtitle}</div>}
      </div>
      {actions && <div className={headerActionRowClass}>{actions}</div>}
    </div>
  )
}
