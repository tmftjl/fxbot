import { Badge } from '@/components/ui/badge'
import type { MembershipGroup } from '@/lib/api/account'
import { cn } from '@/lib/utils'

import { daysRemaining } from './datetime'

export type MembershipStatus = 'active' | 'soon' | 'today' | 'expired' | 'unknown'

const STATUS_META: Record<MembershipStatus, { label: string; className: string }> = {
  active: {
    label: '有效',
    className:
      'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  },
  soon: {
    label: '即将到期',
    className: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  },
  today: {
    label: '今日到期',
    className: 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  },
  expired: {
    label: '已过期',
    className: 'border-destructive/40 bg-destructive/10 text-destructive',
  },
  unknown: {
    label: '未设置到期',
    className: 'border-border bg-muted text-muted-foreground',
  },
}

export function statusOfGroup(
  group: Pick<MembershipGroup, 'status' | 'expiry' | 'expires_at'>,
  noticeDays: number,
): MembershipStatus {
  if (group.status === 'expired') return 'expired'
  const days = daysRemaining(group.expires_at ?? group.expiry)
  if (days === null) return 'unknown'
  if (days < 0) return 'expired'
  if (days === 0) return 'today'
  if (days <= noticeDays) return 'soon'
  return 'active'
}

export function MembershipStatusBadge({ status }: { status: MembershipStatus }) {
  const meta = STATUS_META[status]
  return (
    <Badge variant="outline" className={cn('px-2 py-0 text-2xs font-medium', meta.className)}>
      {meta.label}
    </Badge>
  )
}
