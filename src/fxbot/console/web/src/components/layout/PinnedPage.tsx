import type * as React from 'react'

import { cn } from '@/lib/utils'

interface PinnedPageProps {
  /** 固定区第一行：标题块 + 与标题同行的操作按钮 */
  header: React.ReactNode
  /** 固定区第二行（可选）：紧贴标题下方的操作控件行 */
  toolbar?: React.ReactNode
  /** 滚动区内容 */
  children: React.ReactNode
  bodyClassName?: string
  className?: string
}

/** 页面组件/网格/行间距统一收口到 `--page-row-gap`。 */
export const pageGapClass = 'gap-[var(--page-row-gap)]'

/** 页面竖向区块堆叠（flex-col + 统一行距）。 */
export const pageStackClass = 'flex flex-col gap-[var(--page-row-gap)]'

/** 标题栏右侧操作按钮组：窄屏撑满换行，sm 起靠右。 */
export const headerActionRowClass =
  'header-action-row flex w-full flex-wrap items-center gap-2 sm:w-auto sm:max-w-full sm:justify-end'

export function PinnedPage({
  header,
  toolbar,
  children,
  bodyClassName,
  className,
}: PinnedPageProps) {
  return (
    <div className={cn('page-pinned', pageStackClass, className)}>
      <div className="page-pinned-header">{header}</div>
      {toolbar ? <div className="page-pinned-toolbar">{toolbar}</div> : null}
      <div className={cn('page-pinned-body', pageStackClass, bodyClassName)}>{children}</div>
    </div>
  )
}
