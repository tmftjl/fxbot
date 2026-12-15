import { useEffect, useId, useMemo, useState } from 'react'
import { AlertCircle } from 'lucide-react'

import { cn } from '@/lib/utils'
import { Textarea } from '@/components/ui/textarea'
import type { ConfigValue } from './types'

interface JsonFieldProps {
  value: ConfigValue
  onChange: (value: ConfigValue) => void
  placeholder?: string
  disabled?: boolean
  rows?: number
  className?: string
  describedBy?: string
}

function toJsonText(value: ConfigValue): string {
  try {
    return JSON.stringify(value, null, 2) ?? ''
  } catch {
    return ''
  }
}

/**
 * 受控 JSON 编辑框：输入期间保留原始文本，只有解析成功时才向父组件提交结构化值。
 * 外部 value 变化（例如「还原默认值」）会刷新草稿，但不会打断正在编辑的等价文本。
 */
export function JsonField({
  value,
  onChange,
  placeholder,
  disabled,
  rows = 6,
  className,
  describedBy,
}: JsonFieldProps) {
  const errorId = useId()
  const [draft, setDraft] = useState(() => toJsonText(value))
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setDraft((prev) => {
      try {
        if (JSON.stringify(JSON.parse(prev)) === JSON.stringify(value)) return prev
      } catch {
        // 草稿非法时直接按外部值重置
      }
      return toJsonText(value)
    })
  }, [value])

  const errorText = useMemo(() => (error ? `JSON 格式错误：${error}` : null), [error])

  return (
    <div className={cn('space-y-1', className)}>
      <Textarea
        value={draft}
        rows={rows}
        disabled={disabled}
        spellCheck={false}
        placeholder={placeholder ?? '{\n  "key": "value"\n}'}
        aria-invalid={Boolean(error)}
        aria-describedby={cn(describedBy, error && errorId) || undefined}
        className={cn(
          'min-h-[120px] resize-y font-mono text-sm',
          error && 'border-destructive focus-visible:ring-destructive',
        )}
        onChange={(event) => {
          const text = event.target.value
          setDraft(text)
          if (!text.trim()) {
            setError(null)
            onChange(null)
            return
          }
          try {
            const parsed = JSON.parse(text) as ConfigValue
            setError(null)
            onChange(parsed)
          } catch (parseError) {
            setError(parseError instanceof Error ? parseError.message : '无法解析')
          }
        }}
      />
      {errorText && (
        <p id={errorId} className="flex items-center gap-1 text-xs text-destructive">
          <AlertCircle className="h-3 w-3 shrink-0" />
          <span>{errorText}</span>
        </p>
      )}
    </div>
  )
}
