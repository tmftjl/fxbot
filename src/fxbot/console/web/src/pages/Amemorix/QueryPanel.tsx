import { useEffect, useState } from 'react'
import { Eye, RefreshCw, Search, Trash2 } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatTime, recordKey } from '@/components/memory/format'
import { JsonView } from '@/components/memory/json-view'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
import { Switch } from '@/components/ui/switch'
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
  amemorixApi,
  type AmemorixRecord,
  type AmemorixRecordDetail,
  type AmemorixSource,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const TYPE_OPTIONS: Array<{ key: string; label: string }> = [
  { key: 'paragraph', label: '段落' },
  { key: 'entity', label: '实体' },
  { key: 'relation', label: '关系' },
  { key: 'episode', label: '片段' },
  { key: 'fact', label: '事实' },
]

const STATUS_LABELS: Record<string, string> = {
  active: '有效',
  deleted: '已删除',
  inactive: '已失效',
  retracted: '已撤回',
}

function statusVariant(status: string): 'default' | 'secondary' | 'destructive' | 'outline' {
  if (status === 'active') return 'secondary'
  if (status === 'deleted' || status === 'retracted') return 'destructive'
  return 'outline'
}

export function QueryPanel({ tenant }: { tenant: string }) {
  const [records, setRecords] = useState<AmemorixRecord[]>([])
  const [recordTypes, setRecordTypes] = useState<string[]>(TYPE_OPTIONS.map((item) => item.key))
  const [queryDraft, setQueryDraft] = useState('')
  const [query, setQuery] = useState('')
  const [includeInactive, setIncludeInactive] = useState(false)
  const [limit, setLimit] = useState(80)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [sources, setSources] = useState<AmemorixSource[]>([])
  const [sourcesLoading, setSourcesLoading] = useState(true)
  const [sourcesError, setSourcesError] = useState<string | null>(null)

  const [selected, setSelected] = useState<AmemorixRecord | null>(null)
  const [detail, setDetail] = useState<AmemorixRecordDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<AmemorixRecord | null>(null)
  const [deleting, setDeleting] = useState(false)

  const typesKey = recordTypes.join(',')

  const loadRecords = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await amemorixApi.records(tenant, {
        query,
        types: typesKey,
        limit,
        includeInactive,
      })
      setRecords(result.items)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载记忆记录失败'))
    } finally {
      setLoading(false)
    }
  }

  const loadSources = async () => {
    setSourcesLoading(true)
    setSourcesError(null)
    try {
      const result = await amemorixApi.sources(tenant)
      setSources(result.items)
    } catch (loadError) {
      setSourcesError(getApiErrorMessage(loadError, '加载记忆来源失败'))
    } finally {
      setSourcesLoading(false)
    }
  }

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    amemorixApi
      .records(tenant, { query, types: typesKey, limit, includeInactive })
      .then((result) => {
        if (!cancelled) setRecords(result.items)
      })
      .catch((loadError) => {
        if (!cancelled) setError(getApiErrorMessage(loadError, '加载记忆记录失败'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [tenant, query, typesKey, limit, includeInactive])

  useEffect(() => {
    let cancelled = false
    setSourcesLoading(true)
    setSourcesError(null)
    amemorixApi
      .sources(tenant)
      .then((result) => {
        if (!cancelled) setSources(result.items)
      })
      .catch((loadError) => {
        if (!cancelled) setSourcesError(getApiErrorMessage(loadError, '加载记忆来源失败'))
      })
      .finally(() => {
        if (!cancelled) setSourcesLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [tenant])

  const toggleType = (key: string) => {
    setRecordTypes((prev) => {
      if (prev.includes(key)) {
        return prev.length > 1 ? prev.filter((item) => item !== key) : prev
      }
      return [...prev, key]
    })
  }

  const submitSearch = () => setQuery(queryDraft.trim())

  const openDetail = async (row: AmemorixRecord) => {
    setSelected(row)
    setDetail(null)
    setDetailLoading(true)
    try {
      const result = await amemorixApi.record(tenant, row.type, row.id)
      setDetail(result)
    } catch (detailError) {
      toast.error(getApiErrorMessage(detailError, '加载记忆详情失败'))
      setSelected(null)
    } finally {
      setDetailLoading(false)
    }
  }

  const removeRecord = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await amemorixApi.deleteRecord(tenant, deleteTarget.type, deleteTarget.id)
      toast.success(deleteTarget.type === 'fact' ? '事实已撤回' : '记忆已删除')
      setDeleteTarget(null)
      if (selected && recordKey(selected) === recordKey(deleteTarget)) {
        setSelected(null)
        setDetail(null)
      }
      await loadRecords()
    } catch (deleteError) {
      toast.error(getApiErrorMessage(deleteError, '删除记忆失败'))
    } finally {
      setDeleting(false)
    }
  }

  const refreshAll = async () => {
    await Promise.all([loadRecords(), loadSources()])
  }

  return (
    <div className="space-y-3">
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">记忆查询</CardTitle>
          <p className="text-xs text-muted-foreground">检索当前会话的段落、实体、关系、情景与事实；结果由服务端按类型和关键字筛选。</p>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-[220px] flex-1 space-y-1">
              <Label className="text-xs">关键字</Label>
              <div className="flex gap-2">
                <Input
                  value={queryDraft}
                  placeholder="搜索内容、实体或事实"
                  onChange={(event) => setQueryDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') submitSearch()
                  }}
                />
                <Button variant="outline" onClick={submitSearch}>
                  <Search className="h-4 w-4" />
                  查询
                </Button>
              </div>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">条数上限</Label>
              <Select value={String(limit)} onValueChange={(value) => setLimit(Number(value))}>
                <SelectTrigger className="w-24">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="50">50</SelectItem>
                  <SelectItem value="80">80</SelectItem>
                  <SelectItem value="120">120</SelectItem>
                  <SelectItem value="200">200</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <label className="flex items-center gap-2 pb-2 text-xs text-muted-foreground">
              <Switch checked={includeInactive} onCheckedChange={setIncludeInactive} />
              包含失效/已删除
            </label>
            <Button variant="outline" onClick={() => void refreshAll()} disabled={loading || sourcesLoading}>
              <RefreshCw className={cn('h-4 w-4', (loading || sourcesLoading) && 'animate-spin')} />
              刷新
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-muted-foreground">类型</span>
            {TYPE_OPTIONS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={cn(
                  'rounded-md border px-2.5 py-1 text-xs transition-colors',
                  recordTypes.includes(item.key)
                    ? 'border-primary bg-primary/10 font-semibold text-primary'
                    : 'border-transparent text-muted-foreground hover:bg-muted',
                )}
                onClick={() => toggleType(item.key)}
              >
                {item.label}
              </button>
            ))}
          </div>

          {error && <ErrorBlock message={error} onRetry={() => void loadRecords()} retrying={loading} />}
          {loading && records.length === 0 ? (
            <LoadingBlock label="正在加载记忆记录…" rows={4} />
          ) : records.length === 0 ? (
            <EmptyBlock
              title="没有记忆记录"
              description={query ? '没有匹配当前关键字和类型的记忆。' : '该会话还没有长期记忆记录。'}
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>类型</TableHead>
                  <TableHead className="min-w-[240px]">内容</TableHead>
                  <TableHead className="min-w-[140px]">来源</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>更新时间</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {records.map((row) => (
                  <TableRow key={recordKey(row)} className="cursor-pointer" onClick={() => void openDetail(row)}>
                    <TableCell>
                      <Badge variant="outline">{TYPE_OPTIONS.find((item) => item.key === row.type)?.label ?? row.type}</Badge>
                    </TableCell>
                    <TableCell className="max-w-[420px]">
                      <div className="truncate font-medium" title={row.title}>
                        {row.title || '—'}
                      </div>
                      <div className="line-clamp-2 text-xs text-muted-foreground">{row.summary || '—'}</div>
                    </TableCell>
                    <TableCell className="max-w-[180px] truncate text-xs" title={row.source_label || row.source}>
                      {row.source_label || row.source || '—'}
                    </TableCell>
                    <TableCell>
                      <Badge variant={statusVariant(row.status)}>{STATUS_LABELS[row.status] ?? row.status}</Badge>
                    </TableCell>
                    <TableCell className="text-xs">{formatTime(row.updated_at || row.created_at)}</TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-1" onClick={(event) => event.stopPropagation()}>
                        <Button variant="ghost" size="sm" onClick={() => void openDetail(row)}>
                          <Eye className="h-3.5 w-3.5" />
                          详情
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-destructive hover:text-destructive"
                          disabled={row.type === 'episode'}
                          title={row.type === 'episode' ? '情景片段由段落自动生成，不能单独删除' : undefined}
                          onClick={() => setDeleteTarget(row)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          {row.type === 'fact' ? '撤回' : '删除'}
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle className="text-base">记忆来源</CardTitle>
          <Button variant="ghost" size="sm" onClick={() => void loadSources()} disabled={sourcesLoading}>
            <RefreshCw className={cn('h-4 w-4', sourcesLoading && 'animate-spin')} />
            刷新
          </Button>
        </CardHeader>
        <CardContent>
          {sourcesError && <ErrorBlock message={sourcesError} onRetry={() => void loadSources()} retrying={sourcesLoading} />}
          {sourcesLoading && sources.length === 0 ? (
            <LoadingBlock label="正在加载来源…" rows={2} />
          ) : sources.length === 0 ? (
            <EmptyBlock title="没有来源" description="写入长期记忆后会按来源聚合。" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="min-w-[240px]">来源</TableHead>
                  <TableHead>段落数</TableHead>
                  <TableHead>最近写入</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sources.map((row) => (
                  <TableRow key={row.source}>
                    <TableCell>
                      <div className="font-medium">{row.source_label || row.source}</div>
                      <div className="font-mono text-2xs text-muted-foreground">{row.source}</div>
                    </TableCell>
                    <TableCell className="tabular-nums">{row.count}</TableCell>
                    <TableCell className="text-xs">{formatTime(row.last_updated)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog
        open={Boolean(selected)}
        onOpenChange={(next) => {
          if (!next) {
            setSelected(null)
            setDetail(null)
          }
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>{selected?.title || '记忆详情'}</DialogTitle>
            <DialogDescription>
              {selected
                ? `${TYPE_OPTIONS.find((item) => item.key === selected.type)?.label ?? selected.type} · ${STATUS_LABELS[selected.status] ?? selected.status} · ${formatTime(selected.updated_at || selected.created_at)}`
                : ''}
            </DialogDescription>
          </DialogHeader>
          {detailLoading ? (
            <LoadingBlock label="正在加载详情…" rows={3} />
          ) : detail ? (
            <div className="space-y-4 text-sm">
              <div className="grid gap-2 rounded-lg bg-muted/40 p-3 sm:grid-cols-2">
                <span>来源：{detail.record.source_label || detail.record.source || '—'}</span>
                <span>状态：{STATUS_LABELS[detail.record.status] ?? detail.record.status}</span>
                <span>创建：{formatTime(detail.record.created_at)}</span>
                <span>更新：{formatTime(detail.record.updated_at)}</span>
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">摘要</div>
                <p className="whitespace-pre-wrap break-words">{detail.record.summary || '—'}</p>
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">记录元数据</div>
                <JsonView value={detail.detail ?? detail.record.metadata} maxHeight="18rem" />
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">
                  证据段落（{detail.paragraphs.length}）
                </div>
                {detail.paragraphs.length === 0 ? (
                  <p className="text-sm text-muted-foreground">没有证据段落。</p>
                ) : (
                  <div className="max-h-[18rem] space-y-2 overflow-auto pr-1">
                    {detail.paragraphs.map((paragraph) => (
                      <div key={paragraph.hash} className="rounded-md border bg-muted/30 p-2">
                        <p className="whitespace-pre-wrap break-words text-sm">{paragraph.content}</p>
                        <p className="mt-1 text-2xs text-muted-foreground">{formatTime(paragraph.created_at)}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">未获取到详情。</p>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setSelected(null)}>
              关闭
            </Button>
            {selected && selected.type !== 'episode' && (
              <Button
                variant="destructive"
                onClick={() => {
                  setDeleteTarget(selected)
                  setSelected(null)
                  setDetail(null)
                }}
                disabled={deleting}
              >
                <Trash2 className="h-4 w-4" />
                {selected.type === 'fact' ? '撤回事实' : '删除记录'}
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null)
        }}
        title={deleteTarget?.type === 'fact' ? '撤回事实' : '删除记忆'}
        description={`确认${deleteTarget?.type === 'fact' ? '撤回' : '删除'}「${deleteTarget?.title ?? ''}」？${
          deleteTarget?.type === 'fact' ? '撤回后可在记忆抹除中恢复。' : '删除后进入回收站，可在保留期内恢复。'
        }`}
        confirmLabel={deleteTarget?.type === 'fact' ? '撤回' : '删除'}
        destructive
        loading={deleting}
        onConfirm={() => void removeRecord()}
      />
    </div>
  )
}
