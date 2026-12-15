import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  Bell,
  CalendarClock,
  CalendarPlus,
  CheckCircle2,
  LogOut,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Search,
  Send,
  Trash2,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { CodesPanel } from '@/components/account/CodesPanel'
import { GroupEditorDialog } from '@/components/account/GroupEditorDialog'
import { NotifyDialog } from '@/components/account/NotifyDialog'
import { ConsoleExtendDialog, GroupExtendDialog } from '@/components/account/RenewDialog'
import {
  MembershipStatusBadge,
  statusOfGroup,
  type MembershipStatus,
} from '@/components/account/StatusBadge'
import { daysRemaining, formatDateTime, parseApiDate } from '@/components/account/datetime'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  accountApi,
  membershipApi,
  type AccountBot,
  type MembershipCode,
  type MembershipGroup,
  type MembershipNotifyResult,
} from '@/lib/api/account'
import { cn } from '@/lib/utils'

type PendingAction =
  | { kind: 'remind'; group: MembershipGroup }
  | { kind: 'leave'; group: MembershipGroup }
  | { kind: 'delete'; group: MembershipGroup }
  | { kind: 'job' }
  | null

const STATUS_FILTERS: Array<{ value: string; label: string }> = [
  { value: 'all', label: '全部状态' },
  { value: 'active', label: '有效' },
  { value: 'soon', label: '即将到期' },
  { value: 'today', label: '今日到期' },
  { value: 'expired', label: '已过期' },
  { value: 'unknown', label: '未设置到期' },
]

function remainingText(group: MembershipGroup): string {
  const days = daysRemaining(group.expires_at ?? group.expiry)
  if (days === null) return '-'
  if (days < 0) return `已过期 ${Math.abs(days)} 天`
  return `${days} 天`
}

function groupSearchText(group: MembershipGroup): string {
  return [group.group_id, group.managed_by_bot, group.remark]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
}

export default function MembershipPage() {
  const [groups, setGroups] = useState<MembershipGroup[]>([])
  const [summaryData, setSummaryData] = useState<Record<string, MembershipGroup>>({})
  const [codes, setCodes] = useState<MembershipCode[]>([])
  const [bots, setBots] = useState<AccountBot[]>([])
  const [noticeDays, setNoticeDays] = useState(7)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [codesLoading, setCodesLoading] = useState(false)
  const [codesError, setCodesError] = useState<string | null>(null)

  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [selected, setSelected] = useState<Set<string>>(new Set())

  const [editor, setEditor] = useState<
    { mode: 'create' | 'edit'; group: MembershipGroup | null } | null
  >(null)
  const [renewTarget, setRenewTarget] = useState<MembershipGroup | null>(null)
  const [consoleRenewOpen, setConsoleRenewOpen] = useState(false)
  const [notifyOpen, setNotifyOpen] = useState(false)
  const [notifyResult, setNotifyResult] = useState<MembershipNotifyResult | null>(null)
  const [pending, setPending] = useState<PendingAction>(null)
  const [actionBusy, setActionBusy] = useState(false)

  const loadSeqRef = useRef(0)

  const load = async (refresh = false) => {
    const seq = ++loadSeqRef.current
    if (refresh) setRefreshing(true)
    else if (groups.length === 0) setLoading(true)
    setError(null)
    setCodesLoading(true)
    setCodesError(null)

    const [groupsResult, dataResult, codesResult, botsResult, settingsResult] =
      await Promise.allSettled([
        membershipApi.groups(),
        membershipApi.data(),
        membershipApi.codes(),
        accountApi.bots(),
        accountApi.membershipSettings(),
      ])

    if (seq !== loadSeqRef.current) return

    if (groupsResult.status === 'fulfilled') {
      setGroups(groupsResult.value)
    } else {
      const message = getApiErrorMessage(groupsResult.reason, '加载会员群失败')
      setError(message)
      toast.error(message)
    }

    if (dataResult.status === 'fulfilled') setSummaryData(dataResult.value)

    if (codesResult.status === 'fulfilled') {
      const rows = Object.entries(codesResult.value).map(([code, info]) => ({
        ...info,
        code: info.code || code,
      }))
      rows.sort(
        (a, b) =>
          (parseApiDate(b.generated_time)?.getTime() ?? 0) -
          (parseApiDate(a.generated_time)?.getTime() ?? 0),
      )
      setCodes(rows)
    } else {
      setCodesError(getApiErrorMessage(codesResult.reason, '加载续费码失败'))
    }

    if (botsResult.status === 'fulfilled') setBots(botsResult.value)
    if (settingsResult.status === 'fulfilled') {
      setNoticeDays(settingsResult.value.expireNoticeDays)
    }

    setLoading(false)
    setRefreshing(false)
    setCodesLoading(false)
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    setPage(1)
  }, [search, statusFilter, pageSize])

  const statusCounts = useMemo(() => {
    const values = Object.values(summaryData)
    const source = values.length > 0 ? values : groups
    const counts: Record<MembershipStatus, number> = {
      active: 0,
      soon: 0,
      today: 0,
      expired: 0,
      unknown: 0,
    }
    for (const group of source) counts[statusOfGroup(group, noticeDays)] += 1
    return counts
  }, [summaryData, groups, noticeDays])

  const filteredGroups = useMemo(() => {
    const query = search.trim().toLowerCase()
    const result = groups.filter((group) => {
      if (query && !groupSearchText(group).includes(query)) return false
      if (statusFilter !== 'all' && statusOfGroup(group, noticeDays) !== statusFilter) return false
      return true
    })
    result.sort((a, b) => {
      const left = parseApiDate(a.expires_at ?? a.expiry)
      const right = parseApiDate(b.expires_at ?? b.expiry)
      if (!left && !right) return a.group_id.localeCompare(b.group_id)
      if (!left) return 1
      if (!right) return -1
      return left.getTime() - right.getTime() || a.group_id.localeCompare(b.group_id)
    })
    return result
  }, [groups, search, statusFilter, noticeDays])

  const totalPages = Math.max(1, Math.ceil(filteredGroups.length / pageSize))
  const currentPage = Math.min(page, totalPages)
  const pageGroups = filteredGroups.slice((currentPage - 1) * pageSize, currentPage * pageSize)
  const selectedGroups = useMemo(
    () => groups.filter((group) => selected.has(group.group_id)),
    [groups, selected],
  )
  const pageAllSelected =
    pageGroups.length > 0 && pageGroups.every((group) => selected.has(group.group_id))

  const togglePage = (checked: boolean) => {
    setSelected((prev) => {
      const next = new Set(prev)
      for (const group of pageGroups) {
        if (checked) next.add(group.group_id)
        else next.delete(group.group_id)
      }
      return next
    })
  }

  const toggleOne = (groupId: string, checked: boolean) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (checked) next.add(groupId)
      else next.delete(groupId)
      return next
    })
  }

  const removeSelection = (groupId: string) => {
    setSelected((prev) => {
      if (!prev.has(groupId)) return prev
      const next = new Set(prev)
      next.delete(groupId)
      return next
    })
  }

  const runPending = async () => {
    if (!pending) return
    setActionBusy(true)
    try {
      if (pending.kind === 'remind') {
        await membershipApi.remind(pending.group.group_id)
        toast.success(`已向 ${pending.group.group_id} 发送续费提醒`)
      } else if (pending.kind === 'leave') {
        await membershipApi.leave(pending.group.group_id)
        toast.success(`已退出 ${pending.group.group_id} 并删除会员记录`)
        removeSelection(pending.group.group_id)
      } else if (pending.kind === 'delete') {
        await membershipApi.remove(pending.group.group_id)
        toast.success(`已删除 ${pending.group.group_id} 的会员记录`)
        removeSelection(pending.group.group_id)
      } else {
        const result = await membershipApi.runJob()
        toast.success(`维护任务完成：过期 ${result.expired} 个，退群 ${result.left} 个`)
      }
      setPending(null)
      await load(true)
    } catch (actionError) {
      toast.error(getApiErrorMessage(actionError, '操作失败'))
    } finally {
      setActionBusy(false)
    }
  }

  const confirmMeta = (() => {
    if (!pending) {
      return { title: '', description: null, label: '确认', destructive: false }
    }
    if (pending.kind === 'remind') {
      return {
        title: `发送续费提醒 · ${pending.group.group_id}`,
        description: '向该群发送当前到期时间与续费联系方式；需要该群有在线 Bot。',
        label: '发送提醒',
        destructive: false,
      }
    }
    if (pending.kind === 'leave') {
      return {
        title: `退群并删除记录 · ${pending.group.group_id}`,
        description: '机器人会立即退出该群，同时删除会员记录。此操作不可撤销。',
        label: '确认退群',
        destructive: true,
      }
    }
    if (pending.kind === 'delete') {
      return {
        title: `删除会员记录 · ${pending.group.group_id}`,
        description: '只删除会员记录，不会让机器人退群，也不影响群内成员。',
        label: '删除记录',
        destructive: true,
      }
    }
    return {
      title: '立即运行维护任务',
      description: '将检查所有会员群，按到期时间更新状态并执行配置的退群动作，结果会刷新列表。',
      label: '立即运行',
      destructive: false,
    }
  })()

  const header = (
    <AiPageHeader
      title="会员续费"
      subtitle="群组到期、续费码、快速续费与批量通知"
      actions={
        <>
          <Button variant="outline" onClick={() => void load(true)} disabled={refreshing}>
            <RefreshCw className={cn('h-4 w-4', refreshing && 'animate-spin')} />
            {refreshing ? '刷新中…' : '刷新'}
          </Button>
          <Button variant="outline" onClick={() => setConsoleRenewOpen(true)}>
            <CalendarPlus className="h-4 w-4" />
            按时长续费
          </Button>
          <Button onClick={() => setEditor({ mode: 'create', group: null })}>
            <Plus className="h-4 w-4" />
            新增会员群
          </Button>
        </>
      }
    />
  )

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={search}
          placeholder="搜索群号 / Bot / 备注"
          className="h-9 w-56 pl-8"
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>
      <Select value={statusFilter} onValueChange={setStatusFilter}>
        <SelectTrigger className="h-9 w-36">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {STATUS_FILTERS.map((item) => (
            <SelectItem key={item.value} value={item.value}>
              {item.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select value={String(pageSize)} onValueChange={(value) => setPageSize(Number(value))}>
        <SelectTrigger className="h-9 w-32">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="10">每页 10</SelectItem>
          <SelectItem value="20">每页 20</SelectItem>
          <SelectItem value="50">每页 50</SelectItem>
          <SelectItem value="100">每页 100</SelectItem>
        </SelectContent>
      </Select>
      <div className="ml-auto flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={selectedGroups.length === 0 || actionBusy}
          onClick={() => setNotifyOpen(true)}
        >
          <Send className="h-3.5 w-3.5" />
          通知已选 {selectedGroups.length > 0 ? `(${selectedGroups.length})` : ''}
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={actionBusy}
          onClick={() => setPending({ kind: 'job' })}
        >
          <Play className="h-3.5 w-3.5" />
          运行维护任务
        </Button>
      </div>
    </div>
  )

  let tableContent: ReactNode
  if (loading && groups.length === 0) {
    tableContent = <LoadingBlock label="正在加载会员群…" rows={5} />
  } else if (error && groups.length === 0) {
    tableContent = <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />
  } else if (filteredGroups.length === 0) {
    tableContent = (
      <EmptyBlock
        title={groups.length === 0 ? '还没有会员群记录' : '没有符合条件的会员群'}
        description={
          groups.length === 0
            ? '新增会员群，或用「按时长续费」直接创建记录。'
            : '调整搜索关键字或状态筛选后再试。'
        }
        icon={<CalendarClock className="h-8 w-8" />}
        action={
          groups.length === 0 ? (
            <Button onClick={() => setEditor({ mode: 'create', group: null })}>
              <Plus className="h-4 w-4" />
              新增会员群
            </Button>
          ) : undefined
        }
      />
    )
  } else {
    tableContent = (
      <>
        {error && <ErrorBlock message={error} onRetry={() => void load(true)} retrying={refreshing} />}
        <div className="overflow-hidden rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40">
                <TableHead className="w-10">
                  <Checkbox
                    checked={pageAllSelected}
                    aria-label="选择当前页全部会员群"
                    onCheckedChange={(checked) => togglePage(checked === true)}
                  />
                </TableHead>
                <TableHead>群号 / 备注</TableHead>
                <TableHead>管理 Bot</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>到期时间</TableHead>
                <TableHead>剩余</TableHead>
                <TableHead className="text-right">操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {pageGroups.map((group) => {
                const status = statusOfGroup(group, noticeDays)
                return (
                  <TableRow key={group.group_id}>
                    <TableCell>
                      <Checkbox
                        checked={selected.has(group.group_id)}
                        aria-label={`选择 ${group.group_id}`}
                        onCheckedChange={(checked) =>
                          toggleOne(group.group_id, checked === true)
                        }
                      />
                    </TableCell>
                    <TableCell className="min-w-[160px]">
                      <div className="font-mono text-sm">{group.group_id}</div>
                      {group.remark && (
                        <div className="mt-0.5 max-w-[260px] truncate text-xs text-muted-foreground" title={group.remark}>
                          {group.remark}
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="max-w-[200px] truncate text-sm">
                      {group.managed_by_bot || '-'}
                    </TableCell>
                    <TableCell>
                      <MembershipStatusBadge status={status} />
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-sm">
                      {formatDateTime(group.expires_at ?? group.expiry)}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-sm">
                      <span
                        className={cn(
                          status === 'expired' && 'text-destructive',
                          (status === 'soon' || status === 'today') &&
                            'text-amber-600 dark:text-amber-400',
                        )}
                      >
                        {remainingText(group)}
                      </span>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap items-center justify-end gap-0.5">
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-9 px-2"
                          disabled={actionBusy}
                          onClick={() => setEditor({ mode: 'edit', group })}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                          编辑
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-9 px-2"
                          disabled={actionBusy}
                          onClick={() => setRenewTarget(group)}
                        >
                          <CalendarPlus className="h-3.5 w-3.5" />
                          续费
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-9 px-2"
                          disabled={actionBusy}
                          onClick={() => setPending({ kind: 'remind', group })}
                        >
                          <Bell className="h-3.5 w-3.5" />
                          提醒
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-9 px-2 text-destructive hover:text-destructive"
                          disabled={actionBusy}
                          onClick={() => setPending({ kind: 'leave', group })}
                        >
                          <LogOut className="h-3.5 w-3.5" />
                          退群
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-9 px-2 text-destructive hover:text-destructive"
                          disabled={actionBusy}
                          onClick={() => setPending({ kind: 'delete', group })}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          删除
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
          <span>
            共 {filteredGroups.length} 条 · 第 {currentPage}/{totalPages} 页
          </span>
          <div className="flex items-center gap-1">
            <Button
              variant="outline"
              size="sm"
              disabled={currentPage <= 1}
              onClick={() => setPage(Math.max(1, currentPage - 1))}
            >
              上一页
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={currentPage >= totalPages}
              onClick={() => setPage(Math.min(totalPages, currentPage + 1))}
            >
              下一页
            </Button>
          </div>
        </div>
      </>
    )
  }

  return (
    <>
      <PinnedPage header={header} toolbar={toolbar}>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <SummaryCard label="总群数" value={statusCounts.active + statusCounts.soon + statusCounts.today + statusCounts.expired + statusCounts.unknown} tone="default" />
          <SummaryCard label="有效" value={statusCounts.active} tone="emerald" />
          <SummaryCard label="即将到期" value={statusCounts.soon} tone="amber" />
          <SummaryCard label="今日到期" value={statusCounts.today} tone="amber" />
          <SummaryCard label="已过期" value={statusCounts.expired} tone="red" />
        </div>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <CardTitle className="text-base">
              会员群
              <Badge variant="secondary" className="ml-2 px-1.5 py-0 text-2xs">
                {groups.length}
              </Badge>
            </CardTitle>
            <span className="text-xs text-muted-foreground">提醒阈值 {noticeDays} 天</span>
          </CardHeader>
          <CardContent className="space-y-3">{tableContent}</CardContent>
        </Card>

        {notifyResult && (
          <Alert>
            <AlertTitle className="flex flex-wrap items-center gap-2">
              上次批量通知结果
              <Badge variant="outline" className="border-emerald-500/40 text-emerald-600 dark:text-emerald-300">
                成功 {notifyResult.sent}
              </Badge>
              <Badge variant="outline" className="border-destructive/40 text-destructive">
                  失败 {notifyResult.failed} · 待核对 {notifyResult.unknown}
              </Badge>
              <Button
                variant="ghost"
                size="sm"
                className="ml-auto h-7"
                onClick={() => setNotifyResult(null)}
              >
                清除
              </Button>
            </AlertTitle>
            <AlertDescription>
              <div className="mt-2 max-h-40 space-y-1 overflow-y-auto">
                {(notifyResult.items ?? []).map((item) => (
                  <div key={item.group_id} className="flex items-start gap-2 text-xs">
                    {item.success ? (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                    ) : (
                      <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />
                    )}
                    <span className="font-mono">{item.group_id}</span>
                    <span className="text-muted-foreground">
                      {item.success ? '发送成功' : item.error || '发送失败'}
                    </span>
                  </div>
                ))}
                {(notifyResult.items ?? []).length === 0 && (
                  <p className="text-xs text-muted-foreground">后端未返回逐项结果。</p>
                )}
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                失败项不会自动重投，请确认原因后手动再次发送。
              </p>
            </AlertDescription>
          </Alert>
        )}

        <CodesPanel
          codes={codes}
          loading={codesLoading}
          error={codesError}
          onRefresh={() => load(true)}
        />
      </PinnedPage>

      <GroupEditorDialog
        open={editor !== null}
        mode={editor?.mode ?? 'create'}
        group={editor?.group ?? null}
        bots={bots}
        onOpenChange={(open) => {
          if (!open) setEditor(null)
        }}
        onSaved={() => load(true)}
      />

      <GroupExtendDialog
        open={renewTarget !== null}
        group={renewTarget}
        onOpenChange={(open) => {
          if (!open) setRenewTarget(null)
        }}
        onSaved={() => load(true)}
      />

      <ConsoleExtendDialog
        open={consoleRenewOpen}
        onOpenChange={setConsoleRenewOpen}
        onSaved={() => load(true)}
      />

      <NotifyDialog
        open={notifyOpen}
        targets={selectedGroups}
        onOpenChange={setNotifyOpen}
        onResult={(result) => {
          setNotifyResult(result)
          void load(true)
        }}
      />

      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open && !actionBusy) setPending(null)
        }}
        title={confirmMeta.title}
        description={confirmMeta.description}
        confirmLabel={confirmMeta.label}
        destructive={confirmMeta.destructive}
        loading={actionBusy}
        onConfirm={() => void runPending()}
      />
    </>
  )
}

function SummaryCard({
  label,
  value,
  tone,
}: {
  label: string
  value: number
  tone: 'default' | 'emerald' | 'amber' | 'red'
}) {
  const toneClass =
    tone === 'emerald'
      ? 'text-emerald-600 dark:text-emerald-400'
      : tone === 'amber'
        ? 'text-amber-600 dark:text-amber-400'
        : tone === 'red'
          ? 'text-destructive'
          : 'text-foreground'
  return (
    <Card>
      <CardContent className="p-4 sm:p-4">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className={cn('mt-1 text-2xl font-semibold tabular-nums', toneClass)}>{value}</div>
      </CardContent>
    </Card>
  )
}
