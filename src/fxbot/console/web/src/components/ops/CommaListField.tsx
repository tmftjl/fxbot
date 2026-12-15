import { useEffect, useState } from 'react'

import { Input } from '@/components/ui/input'

function parseList(value: string): string[] {
  return value
    .split(/[,，\s]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function formatList(value: string[]): string {
  return value.join(', ')
}

function sameList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, index) => item === b[index])
}

interface CommaListFieldProps {
  value: string[]
  onChange: (value: string[]) => void
  placeholder?: string
  disabled?: boolean
}

/** 逗号/空白分隔的 ID 列表：输入期间保留原文，解析结果同步给父组件。 */
export function CommaListField({ value, onChange, placeholder, disabled }: CommaListFieldProps) {
  const [draft, setDraft] = useState(() => formatList(value))

  useEffect(() => {
    setDraft((previous) => (sameList(parseList(previous), value) ? previous : formatList(value)))
  }, [value])

  return (
    <div className="space-y-1">
      <Input
        value={draft}
        placeholder={placeholder ?? '逗号分隔，例如 123456, 789012'}
        disabled={disabled}
        onChange={(event) => {
          const text = event.target.value
          setDraft(text)
          onChange(parseList(text))
        }}
      />
      <p className="text-xs text-muted-foreground">共 {value.length} 项</p>
    </div>
  )
}
