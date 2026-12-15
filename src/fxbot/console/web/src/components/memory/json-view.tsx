import { cn } from '@/lib/utils'
import { prettyJson } from './format'

interface JsonViewProps {
  value: unknown
  className?: string
  maxHeight?: string
}

/** 只读 JSON 展示；用于详情、配置与计划。 */
export function JsonView({ value, className, maxHeight }: JsonViewProps) {
  return (
    <pre
      className={cn(
        'overflow-auto rounded-md border bg-muted/40 p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap',
        className,
      )}
      style={maxHeight ? { maxHeight } : undefined}
    >
      {prettyJson(value)}
    </pre>
  )
}
