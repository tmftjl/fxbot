import { ChevronLeft, ChevronRight } from 'lucide-react'

import { Button } from '@/components/ui/button'

interface PagerProps {
  offset: number
  total: number
  pageSize: number
  onChange: (offset: number) => void
  disabled?: boolean
}

/** 服务端 offset/limit 分页；总数来自接口而不是本地数组长度。 */
export function Pager({ offset, total, pageSize, onChange, disabled }: PagerProps) {
  const page = Math.floor(offset / pageSize) + 1
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      <Button
        variant="outline"
        size="sm"
        disabled={disabled || offset <= 0}
        onClick={() => onChange(Math.max(0, offset - pageSize))}
      >
        <ChevronLeft className="h-4 w-4" />
        上一页
      </Button>
      <span className="text-xs text-muted-foreground">
        {page} / {pages} · 共 {total} 条
      </span>
      <Button
        variant="outline"
        size="sm"
        disabled={disabled || offset + pageSize >= total}
        onClick={() => onChange(offset + pageSize)}
      >
        下一页
        <ChevronRight className="h-4 w-4" />
      </Button>
    </div>
  )
}
