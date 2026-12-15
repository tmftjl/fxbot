// Adapted from gsuid_hub searchable-menu (GPL-3.0), without the cmdk dependency.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Search } from 'lucide-react'
import { cn } from '@/lib/utils'
import { Input } from '@/components/ui/input'

export interface SearchableMenuItem {
  value: string
  label: string
  icon?: ReactNode
  disabled?: boolean
  keywords?: string[]
}

interface SearchableMenuContentProps {
  items: SearchableMenuItem[]
  value?: string
  onSelect: (value: string) => void
  searchPlaceholder?: string
  emptyText?: string
}

/** 搜索 + 选项列表；保持与 gsuid_hub 相同的 props 契约，不引入额外依赖。 */
export function SearchableMenuContent({
  items,
  value,
  onSelect,
  searchPlaceholder = '搜索',
  emptyText = '没有匹配项',
}: SearchableMenuContentProps) {
  const [query, setQuery] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    if (!keyword) return items
    return items.filter((item) => {
      const haystack = [item.label, item.value, ...(item.keywords ?? [])].join(' ').toLowerCase()
      return haystack.includes(keyword)
    })
  }, [items, query])

  return (
    <div data-searchable-menu="" className="flex min-h-0 w-full flex-col">
      <div className="flex items-center gap-2 border-b border-border/50 px-2.5">
        <Search className="h-4 w-4 shrink-0 text-muted-foreground" />
        <Input
          ref={inputRef}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={searchPlaceholder}
          className="h-9 border-0 bg-transparent px-0 text-sm shadow-none focus-visible:ring-0"
        />
      </div>
      <div className="max-h-72 min-h-0 flex-1 overflow-y-auto p-1">
        {filtered.length === 0 ? (
          <div className="px-2 py-3 text-center text-sm text-muted-foreground">{emptyText}</div>
        ) : (
          filtered.map((item) => {
            const selected = item.value === value
            return (
              <button
                key={item.value}
                type="button"
                disabled={item.disabled}
                data-active={selected ? 'true' : undefined}
                onClick={() => onSelect(item.value)}
                className={cn(
                  'flex w-full min-w-0 cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm outline-none transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-50',
                  selected && 'bg-accent text-accent-foreground',
                )}
              >
                <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center [&>img]:h-4 [&>img]:w-4 [&>svg]:h-4 [&>svg]:w-4">
                  {item.icon ?? null}
                </span>
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
              </button>
            )
          })
        )}
      </div>
    </div>
  )
}
