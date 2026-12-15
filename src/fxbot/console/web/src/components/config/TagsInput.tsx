import { useState, type KeyboardEvent } from 'react'
import { Plus, Search, X } from 'lucide-react'

import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'
import { normalizeOptions } from './types'

interface TagsInputProps {
  value: string[]
  onChange: (value: string[]) => void
  options?: Array<string | { value: string; label: string }>
  placeholder?: string
  disabled?: boolean
  className?: string
}

/** 受控多值输入：少量标签直接展示，更多标签收进弹层搜索/添加。 */
export function TagsInput({
  value,
  onChange,
  options,
  placeholder = '输入后回车添加',
  disabled,
  className,
}: TagsInputProps) {
  const [draft, setDraft] = useState('')
  const [open, setOpen] = useState(false)
  const suggestions = normalizeOptions(options)

  const add = (raw: string) => {
    const next = raw.trim()
    if (!next || value.includes(next)) return
    onChange([...value, next])
    setDraft('')
  }

  const remove = (tag: string) => {
    onChange(value.filter((item) => item !== tag))
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter' || event.key === ',') {
      event.preventDefault()
      add(draft)
      return
    }
    if (event.key === 'Backspace' && draft === '' && value.length > 0) {
      event.preventDefault()
      onChange(value.slice(0, -1))
    }
  }

  const visible = value.slice(0, 2)
  const keyword = draft.trim().toLowerCase()
  const matchedSuggestions = suggestions
    .filter(
      (option) =>
        !value.includes(option.value) &&
        (!keyword ||
          option.label.toLowerCase().includes(keyword) ||
          option.value.toLowerCase().includes(keyword)),
    )
    .slice(0, 20)

  const tagChip = (tag: string, allowRemove: boolean) => (
    <span
      key={tag}
      className="inline-flex max-w-full items-center gap-1 rounded-md bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary"
    >
      <span className="truncate">{tag}</span>
      {allowRemove && !disabled && (
        <button
          type="button"
          onClick={() => remove(tag)}
          className="shrink-0 rounded-sm hover:text-destructive focus-visible:outline-none"
          aria-label={`移除 ${tag}`}
        >
          <X className="h-3 w-3" />
        </button>
      )}
    </span>
  )

  if (value.length === 0) {
    return (
      <div
        className={cn(
          'flex h-9 w-full items-center gap-1.5 overflow-hidden rounded-md border border-input bg-background px-2 ring-offset-background focus-within:border-primary focus-within:ring-0 focus-within:ring-offset-0',
          disabled && 'cursor-not-allowed opacity-50',
          className,
        )}
      >
        <input
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          onBlur={() => {
            if (draft.trim()) add(draft)
          }}
          placeholder={placeholder}
          disabled={disabled}
          className="min-w-0 flex-1 bg-transparent px-1 py-0.5 text-sm outline-none placeholder:text-muted-foreground disabled:cursor-not-allowed"
        />
      </div>
    )
  }

  return (
    <div
      className={cn(
        'flex h-9 w-full items-center gap-1.5 overflow-hidden rounded-md border border-input bg-background px-2 ring-offset-background focus-within:border-primary focus-within:ring-0 focus-within:ring-offset-0',
        disabled && 'cursor-not-allowed opacity-50',
        className,
      )}
    >
      <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden">
        {visible.map((tag) => (
          <span key={tag} className="min-w-0 max-w-[45%]">
            {tagChip(tag, true)}
          </span>
        ))}
      </div>
      <Popover
        open={open}
        onOpenChange={(next) => {
          setOpen(next)
          if (!next) setDraft('')
        }}
      >
        <PopoverTrigger asChild>
          <button
            type="button"
            disabled={disabled}
            className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md bg-primary/10 px-2 text-xs font-medium text-primary transition-colors hover:bg-primary/20 disabled:cursor-not-allowed"
          >
            <Plus className="h-3.5 w-3.5" />
            更多
          </button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-80 p-0">
          <div className="border-b border-border/60 p-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="搜索或者直接输入新增标签..."
                aria-label="搜索或者直接输入新增标签"
                className="h-9 pl-8"
                autoFocus
              />
            </div>
          </div>
          <div className="space-y-2 p-3">
            <p className="text-xs font-medium text-muted-foreground">
              已添加的标签 ({value.length})
            </p>
            <div className="flex flex-wrap gap-1.5">
              {value.map((tag) => tagChip(tag, true))}
            </div>
            {matchedSuggestions.length > 0 && (
              <div className="space-y-1 border-t border-border/50 pt-2">
                <p className="text-xs text-muted-foreground">可选标签</p>
                <div className="flex flex-wrap gap-1.5">
                  {matchedSuggestions.map((option) => (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => add(option.value)}
                      className="rounded-md border border-border/60 px-2 py-0.5 text-xs text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
                    >
                      + {option.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </PopoverContent>
      </Popover>
    </div>
  )
}
