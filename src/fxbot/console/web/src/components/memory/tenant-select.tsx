import { MessagesSquare } from 'lucide-react'

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import type { ChatTenant } from '@/lib/api/memory'

interface TenantSelectProps {
  tenants: ChatTenant[]
  value: string
  onChange: (tenant: string) => void
  loading?: boolean
  placeholder?: string
}

/** 学习与长期记忆共用的会话选择器。 */
export function TenantSelect({
  tenants,
  value,
  onChange,
  loading,
  placeholder = '选择会话',
}: TenantSelectProps) {
  if (tenants.length === 0) {
    return <span className="text-sm text-muted-foreground">暂无有消息的会话</span>
  }
  const selected = tenants.find((item) => item.tenant === value)
  return (
    <div className="flex min-w-0 items-center gap-2">
      <MessagesSquare className="h-4 w-4 shrink-0 text-muted-foreground" />
      <Select value={value || undefined} onValueChange={onChange} disabled={loading}>
        <SelectTrigger className="w-full min-w-[240px] sm:w-[480px]">
          <SelectValue
            placeholder={placeholder}
            className="min-w-0 flex-1 truncate text-left"
          >
            {selected ? selected.tenant : null}
          </SelectValue>
        </SelectTrigger>
        <SelectContent>
          {tenants.map((item) => {
            return (
              <SelectItem key={item.tenant} value={item.tenant} title={item.tenant}>
                <span className="flex min-w-0 flex-col items-start">
                  <span className="max-w-[520px] truncate text-sm">{item.tenant}</span>
                  <span className="max-w-[520px] truncate text-2xs text-muted-foreground">
                    {item.messages} 条消息 · 学习 {item.learn_count ?? 0} · 使用 {item.use_count ?? 0}
                  </span>
                </span>
              </SelectItem>
            )
          })}
        </SelectContent>
      </Select>
    </div>
  )
}
