import { Loader2 } from 'lucide-react'

import { cn } from '@/lib/utils'

export function PageSpinner({
  fullPage = false,
  label,
}: {
  fullPage?: boolean
  label?: string
}) {
  return (
    <div
      className={cn(
        'flex items-center justify-center gap-2 text-muted-foreground',
        fullPage ? 'min-h-screen bg-background' : 'flex-1 py-16',
      )}
      role="status"
      aria-live="polite"
    >
      <Loader2 className="h-5 w-5 animate-spin text-primary" />
      {label ? <span className="text-sm">{label}</span> : <span className="sr-only">加载中</span>}
    </div>
  )
}
