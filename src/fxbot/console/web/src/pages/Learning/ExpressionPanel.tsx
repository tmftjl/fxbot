import { useEffect, useState } from 'react'
import { Check, Plus, RefreshCw, Search, Sparkles, Trash2, X } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatCount, formatTime } from '@/components/memory/format'
import { Pager } from '@/components/memory/pager'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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
import { learningApi, type ChatExpression } from '@/lib/api/memory'
import { cn } from '@/lib/utils'
import { LearnDialog } from './LearnDialog'

const PAGE_SIZE = 20

function expressionStatus(row: ChatExpression): { label: string; variant: 'default' | 'secondary' | 'destructive' | 'outline' } {
  if (row.rejected) return { label: '已拒绝', variant: 'destructive' }
  if (row.manual_checked) return { label: '人工生效', variant: 'default' }
  return row.checked
    ? { label: '自动生效', variant: 'secondary' }
    : { label: '待审核', variant: 'outline' }
}

export function ExpressionPanel({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<ChatExpression[]>([])
  const [total, setTotal] = useState(0)
  const [status, setStatus] = useState('all')
  const [searchDraft, setSearchDraft] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState(0)

  const [dialogOpen, setDialogOpen] = useState(false)
  const [situation, setSituation] = useState('')
  const [styleText, setStyleText] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<ChatExpression | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [learnOpen, setLearnOpen] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    learningApi
      .listExpressions(tenant, { status, search, limit: PAGE_SIZE, offset })
      .then((result) => {
        if (cancelled) return
        setItems(result.items)
        setTotal(result.total)
      })
      .catch((loadError) => {
        if (cancelled) return
        setError(getApiErrorMessage(loadError, '加载表达失败'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [tenant, status, search, offset])

  const reload = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await learningApi.listExpressions(tenant, { status, search, limit: PAGE_SIZE, offset })
      setItems(result.items)
      setTotal(result.total)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载表达失败'))
    } finally {
      setLoading(false)
    }
  }

  const submitSearch = () => {
    setOffset(0)
    setSearch(searchDraft.trim())
  }

  const openCreate = () => {
    setSituation('')
    setStyleText('')
    setFormError(null)
    setDialogOpen(true)
  }

  const save = async () => {
    if (!situation.trim() || !styleText.trim()) {
      setFormError('请填写情境和说法')
      return
    }
    setSaving(true)
    setFormError(null)
    try {
      await learningApi.createExpression(tenant, situation.trim(), styleText.trim())
      toast.success('表达已添加')
      setDialogOpen(false)
      await reload()
    } catch (saveError) {
      setFormError(getApiErrorMessage(saveError, '保存表达失败'))
    } finally {
      setSaving(false)
    }
  }

  const review = async (row: ChatExpression, rejected: boolean) => {
    setBusyId(row.id)
    try {
      await learningApi.reviewExpression(tenant, row.id, rejected)
      toast.success(rejected ? '已驳回该表达' : '已通过该表达')
      await reload()
    } catch (reviewError) {
      toast.error(getApiErrorMessage(reviewError, '审核表达失败'))
    } finally {
      setBusyId(0)
    }
  }

  const remove = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await learningApi.deleteExpression(tenant, deleteTarget.id)
      toast.success('表达已删除')
      setDeleteTarget(null)
      if (items.length === 1 && offset > 0) setOffset(Math.max(0, offset - PAGE_SIZE))
      else await reload()
    } catch (deleteError) {
      toast.error(getApiErrorMessage(deleteError, '删除表达失败'))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <Label className="text-xs">状态</Label>
          <Select
            value={status}
            onValueChange={(value) => {
              setStatus(value)
              setOffset(0)
            }}
          >
            <SelectTrigger className="w-32">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部</SelectItem>
              <SelectItem value="active">生效中</SelectItem>
              <SelectItem value="manual">人工生效</SelectItem>
              <SelectItem value="rejected">已拒绝</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="min-w-[200px] flex-1 space-y-1">
          <Label className="text-xs">搜索</Label>
          <div className="flex gap-2">
            <Input
              value={searchDraft}
              placeholder="情境、说法或类型"
              onChange={(event) => setSearchDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') submitSearch()
              }}
            />
            <Button variant="outline" onClick={submitSearch}>
              <Search className="h-4 w-4" />
              搜索
            </Button>
          </div>
        </div>
        <Button variant="outline" onClick={() => void reload()} disabled={loading}>
          <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          刷新
        </Button>
        <Button variant="outline" onClick={() => setLearnOpen(true)}>
          <Sparkles className="h-4 w-4" />
          从文本学习
        </Button>
        <Button onClick={openCreate}>
          <Plus className="h-4 w-4" />
          新增表达
        </Button>
      </div>

      {error && <ErrorBlock message={error} onRetry={() => void reload()} retrying={loading} />}
      {loading && items.length === 0 ? (
        <LoadingBlock label="正在加载表达…" rows={3} />
      ) : items.length === 0 ? (
        <EmptyBlock title="暂无表达" description={search ? '没有匹配的表达条目。' : '该会话还没有学习到表达。'} />
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="min-w-[180px]">情境</TableHead>
                <TableHead className="min-w-[200px]">说法</TableHead>
                <TableHead>类型</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>权重</TableHead>
                <TableHead>学习 / 使用</TableHead>
                <TableHead>最近更新</TableHead>
                <TableHead className="text-right">操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((row) => {
                const badge = expressionStatus(row)
                return (
                  <TableRow key={row.id}>
                    <TableCell className="max-w-[260px] whitespace-pre-wrap break-words text-sm">
                      {row.situation || '—'}
                    </TableCell>
                    <TableCell className="max-w-[300px] whitespace-pre-wrap break-words text-sm">
                      {row.style || '—'}
                    </TableCell>
                    <TableCell>{row.type || '—'}</TableCell>
                    <TableCell>
                      <Badge variant={badge.variant}>{badge.label}</Badge>
                    </TableCell>
                    <TableCell>{formatCount(row.count)}</TableCell>
                    <TableCell>
                      {row.learn_count} / {row.use_count}
                    </TableCell>
                    <TableCell className="text-xs">{formatTime(row.updated_at)}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-emerald-600 hover:text-emerald-600"
                          disabled={busyId === row.id || (row.manual_checked && !row.rejected)}
                          onClick={() => void review(row, false)}
                        >
                          <Check className="h-3.5 w-3.5" />
                          通过
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-amber-600 hover:text-amber-600"
                          disabled={busyId === row.id || (row.manual_checked && row.rejected)}
                          onClick={() => void review(row, true)}
                        >
                          <X className="h-3.5 w-3.5" />
                          驳回
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-destructive hover:text-destructive"
                          disabled={busyId === row.id}
                          onClick={() => setDeleteTarget(row)}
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
          <Pager offset={offset} total={total} pageSize={PAGE_SIZE} onChange={setOffset} disabled={loading} />
        </>
      )}

      <Dialog open={dialogOpen} onOpenChange={(next) => (!saving ? setDialogOpen(next) : undefined)}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>新增表达方式</DialogTitle>
            <DialogDescription>保存后会作为人工表达参与该会话的回复生成。</DialogDescription>
          </DialogHeader>
          {formError && (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="expression-situation">情境</Label>
            <Input
              id="expression-situation"
              value={situation}
              maxLength={60}
              placeholder="例如：对某件事表示惊叹时"
              onChange={(event) => setSituation(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="expression-style">说法</Label>
            <Input
              id="expression-style"
              value={styleText}
              maxLength={60}
              placeholder="例如：我嘞个豆"
              onChange={(event) => setStyleText(event.target.value)}
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)} disabled={saving}>
              取消
            </Button>
            <Button onClick={() => void save()} disabled={saving}>
              {saving ? '保存中…' : '保存'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <LearnDialog
        open={learnOpen}
        tenant={tenant}
        onOpenChange={setLearnOpen}
        onImported={() => void reload()}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null)
        }}
        title="删除表达"
        description={`确认删除表达「${deleteTarget?.style ?? ''}」？删除后不再注入这条情境说法。`}
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void remove()}
      />
    </div>
  )
}
