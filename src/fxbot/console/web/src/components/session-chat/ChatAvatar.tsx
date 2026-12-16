import { useState, type ReactNode } from 'react'

import { cn } from '@/lib/utils'

export function ChatAvatar({ src, name, children, className }: {
  src?: string
  name: string
  children: ReactNode
  className?: string
}) {
  const [failedSource, setFailedSource] = useState('')
  return <span className={cn('flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-border/40 bg-muted text-xs', className)}>
    {src && failedSource !== src
      ? <img src={src} alt={name} loading="lazy" decoding="async" referrerPolicy="no-referrer"
          className="h-full w-full object-cover" onError={() => setFailedSource(src)} />
      : children}
  </span>
}
