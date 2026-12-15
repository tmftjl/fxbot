import { useEffect, useState } from 'react'
import { Pencil, Plus, RefreshCw, Search, Trash2, X } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatTime } from '@/components/memory/format'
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
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorMessage } from '@/lib/api/client'
import { learningApi, type ChatJargon } from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 20

const STATUS_LABEL: Record<string, string> = {
  active: '生效',
  pending: '待推断',
  rejected: '已拒绝',
}

function jargonMeaning(row: ChatJargon): string {
  if (row.meaning) return row.meaning
  if (row.status !== 'pending') return '未推断出释义'
  const threshold = [4, 8, 25, 100].find((value) => value > row.count)
  return threshold ? `出现 ${threshold} 次后推断释义（当前 ${row.count} 次）` : '重复出现后推断释义'
}

export function JargonPanel({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<ChatJargon[]>([])
  const [total, setTotal] = useState(0)
  const [status, setStatus] = useState('all')
  const [searchDraft, setSearchDraft] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<ChatJargon | null>(null)
  const [term, setTerm] = useState('')
  const [meaning, setMeaning] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<ChatJargon | null>(null)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    learningApi
      .listJargon(tenant, { status, search, limit: PAGE_SIZE, offset })
      .then((result) => {
        if (cancelled) return
        setItems(result.items)
        setTotal(result.total)
      })
      .catch((loadError) => {
        if (cancelled) return
        setError(getApiErrorMessage(loadError, '加载黑话失败'))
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
      const result = await learningApi.listJargon(tenant, { status, search, limit: PAGE_SIZE, offset })
      setItems(result.items)
      setTotal(result.total)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载黑话失败'))
    } finally {
      setLoading(false)
    }
  }

  const submitSearch = () => {
    setOffset(0)
    setSearch(searchDraft.trim())
  }

  const openCreate = () => {
    setEditing(null)
    setTerm('')
    setMeaning('')
    setFormError(null)
    setDialogOpen(true)
  }

  const openEdit = (row: ChatJargon) => {
    setEditing(row)
    setTerm(row.term)
    setMeaning(row.meaning)
    setFormError(null)
    setDialogOpen(true)
  }

  const save = async () => {
    const cleanTerm = term.trim()
    const cleanMeaning = meaning.trim()
    if (cleanTerm.length < 2) {
      setFormError('词条至少需要 2 个字')
      return
    }
    if (!cleanMeaning) {
      setFormError('请填写黑话释义')
      return
    }
    setSaving(true)
    setFormError(null)
    try {
      await learningApi.createJargon(tenant, cleanTerm, cleanMeaning)
      toast.success(editing ? '黑话释义已更新' : '黑话已添加')
      setDialogOpen(false)
      await reload()
    } catch (saveError) {
      setFormError(getApiErrorMessage(saveError, '保存黑话失败'))
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await learningApi.deleteJargon(tenant, deleteTarget.id)
      toast.success('黑话已删除')
      setDeleteTarget(null)
      if (items.length === 1 && offset > 0) setOffset(Math.max(0, offset - PAGE_SIZE))
      else await reload()
    } catch (deleteError) {
      toast.error(getApiErrorMessage(deleteError, '删除黑话失败'))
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
              <SelectItem value="pending">待推断</SelectItem>
              <SelectItem value="rejected">已拒绝</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="min-w-[200px] flex-1 space-y-1">
          <Label className="text-xs">搜索</Label>
          <div className="flex gap-2">
            <Input
              value={searchDraft}
              placeholder="词条或释义"
              onChange={(event) => setSearchDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') submitSearch()
              }}
            />
            {search && (
              <Button
                variant="ghost"
                size="icon"
                aria-label="清空搜索"
                onClick={() => {
                  setSearchDraft('')
                  setSearch('')
                  setOffset(0)
                }}
              >
                <X className="h-4 w-4" />
              </Button>
            )}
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
        <Button onClick={openCreate}>
          <Plus className="h-4 w-4" />
          新增黑话
        </Button>
      </div>

      {error && <ErrorBlock message={error} onRetry={() => void reload()} retrying={loading} />}
      {loading && items.length === 0 ? (
        <LoadingBlock label="正在加载黑话…" rows={3} />
      ) : items.length === 0 ? (
        <EmptyBlock title="暂无黑话" description={search ? '没有匹配的黑话条目。' : '该会话还没有学习到黑话。'} />
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>词条</TableHead>
                <TableHead className="min-w-[220px]">释义</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>出现</TableHead>
                <TableHead>学习 / 使用</TableHead>
                <TableHead>最近出现</TableHead>
                <TableHead className="text-right">操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="font-medium">{row.term}</TableCell>
                  <TableCell className="max-w-[340px] whitespace-pre-wrap break-words text-sm">
                    <span className={cn(!row.meaning && 'text-muted-foreground')}>{jargonMeaning(row)}</span>
                  </TableCell>
                  <TableCell>
                    <Badge variant={row.status === 'active' ? 'default' : row.status === 'pending' ? 'secondary' : 'outline'}>
                      {STATUS_LABEL[row.status] ?? row.status}
                    </Badge>
                  </TableCell>
                  <TableCell>{row.count}</TableCell>
                  <TableCell>
                    {row.learn_count} / {row.use_count}
                  </TableCell>
                  <TableCell className="text-xs">{formatTime(row.last_seen)}</TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1">
                      <Button variant="ghost" size="sm" onClick={() => openEdit(row)}>
                        <Pencil className="h-3.5 w-3.5" />
                        编辑
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="text-destructive hover:text-destructive"
                        onClick={() => setDeleteTarget(row)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        删除
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager offset={offset} total={total} pageSize={PAGE_SIZE} onChange={setOffset} disabled={loading} />
        </>
      )}

      <Dialog open={dialogOpen} onOpenChange={(next) => (!saving ? setDialogOpen(next) : undefined)}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{editing ? '编辑黑话释义' : '新增黑话'}</DialogTitle>
            <DialogDescription>同名词条会覆盖旧释义，保存后立即参与该会话的回复。</DialogDescription>
          </DialogHeader>
          {formError && (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="jargon-term">词条</Label>
            <Input
              id="jargon-term"
              value={term}
              maxLength={30}
              disabled={Boolean(editing)}
              placeholder="例如：绝绝子"
              onChange={(event) => setTerm(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="jargon-meaning">释义</Label>
            <Textarea
              id="jargon-meaning"
              rows={4}
              maxLength={1000}
              value={meaning}
              placeholder="例如：形容特别好"
              onChange={(event) => setMeaning(event.target.value)}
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

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null)
        }}
        title="删除黑话"
        description={`确认删除黑话「${deleteTarget?.term ?? ''}」？删除后当前消息不再注入该释义。`}
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void remove()}
      />
    </div>
  )
}
