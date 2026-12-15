import { useEffect, useState } from 'react'
import { PencilLine, RefreshCw, RotateCcw, Search, Trash2 } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatTime, recordKey } from '@/components/memory/format'
import { JsonView } from '@/components/memory/json-view'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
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
import {
  amemorixApi,
  type AmemorixCorrectionItem,
  type AmemorixCorrectionPreview,
  type AmemorixRecycleItem,
  type AmemorixRecord,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const TYPE_LABELS: Record<string, string> = {
  paragraph: '段落',
  relation: '关系',
}

const ACTION_LABELS: Record<string, string> = {
  mark_superseded: '旧记忆失效',
  ingest_text: '写入新记忆',
  refresh_person_profile: '刷新画像',
}

function isCorrectionTarget(row: AmemorixRecord): boolean {
  return row.type === 'paragraph' || row.type === 'relation'
}

export function CorrectionsPanel({ tenant }: { tenant: string }) {
  const [recycleItems, setRecycleItems] = useState<AmemorixRecycleItem[]>([])
  const [recycleLoading, setRecycleLoading] = useState(true)
  const [recycleError, setRecycleError] = useState<string | null>(null)
  const [restoreTarget, setRestoreTarget] = useState<AmemorixRecycleItem | null>(null)
  const [restoring, setRestoring] = useState(false)
  const [purgeConfirm, setPurgeConfirm] = useState(false)
  const [purging, setPurging] = useState(false)

  const [corrections, setCorrections] = useState<AmemorixCorrectionItem[]>([])
  const [correctionKind, setCorrectionKind] = useState('')
  const [correctionLoading, setCorrectionLoading] = useState(true)
  const [correctionError, setCorrectionError] = useState<string | null>(null)
  const [rollbackTarget, setRollbackTarget] = useState<AmemorixCorrectionItem | null>(null)
  const [rollingBack, setRollingBack] = useState(false)

  const [createOpen, setCreateOpen] = useState(false)
  const [candidates, setCandidates] = useState<AmemorixRecord[]>([])
  const [candidateQueryDraft, setCandidateQueryDraft] = useState('')
  const [candidateQuery, setCandidateQuery] = useState('')
  const [candidateLoading, setCandidateLoading] = useState(false)
  const [candidateError, setCandidateError] = useState<string | null>(null)
  const [selectedKeys, setSelectedKeys] = useState<string[]>([])
  const [requestText, setRequestText] = useState('')
  const [plan, setPlan] = useState<AmemorixCorrectionPreview | null>(null)
  const [previewing, setPreviewing] = useState(false)
  const [executing, setExecuting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const loadRecycle = async () => {
    setRecycleLoading(true)
    setRecycleError(null)
    try {
      const result = await amemorixApi.recycle(tenant)
      setRecycleItems(result.items)
    } catch (loadError) {
      setRecycleError(getApiErrorMessage(loadError, '加载回收站失败'))
    } finally {
      setRecycleLoading(false)
    }
  }

  const loadCorrections = async () => {
    setCorrectionLoading(true)
    setCorrectionError(null)
    try {
      const result = await amemorixApi.corrections(tenant, correctionKind)
      setCorrections(result.items)
    } catch (loadError) {
      setCorrectionError(getApiErrorMessage(loadError, '加载纠正记录失败'))
    } finally {
      setCorrectionLoading(false)
    }
  }

  useEffect(() => {
    void loadRecycle()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant])

  useEffect(() => {
    void loadCorrections()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, correctionKind])

  const loadCandidates = async () => {
    setCandidateLoading(true)
    setCandidateError(null)
    try {
      const result = await amemorixApi.records(tenant, {
        query: candidateQuery,
        types: 'paragraph,relation',
        limit: 100,
        includeInactive: false,
      })
      setCandidates(result.items.filter(isCorrectionTarget))
      setSelectedKeys((prev) =>
        prev.filter((key) => result.items.some((row) => recordKey(row) === key)),
      )
    } catch (loadError) {
      setCandidateError(getApiErrorMessage(loadError, '加载可修正记忆失败'))
    } finally {
      setCandidateLoading(false)
    }
  }

  const openCreate = () => {
    setCreateOpen(true)
    setCandidateQueryDraft('')
    setCandidateQuery('')
    setSelectedKeys([])
    setRequestText('')
    setPlan(null)
    setFormError(null)
  }

  useEffect(() => {
    if (!createOpen) return
    void loadCandidates()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [candidateQuery, createOpen])

  const toggleCandidate = (key: string) => {
    setPlan(null)
    setSelectedKeys((prev) => (prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key]))
  }

  const selectedTargets = candidates
    .filter((row) => selectedKeys.includes(recordKey(row)))
    .map((row) => ({
      type: row.type as 'paragraph' | 'relation',
      id: row.id,
    }))

  const preview = async () => {
    if (!requestText.trim()) {
      setFormError('请填写修改内容')
      return
    }
    if (!selectedTargets.length) {
      setFormError('请选择要修正的段落或关系')
      return
    }
    setPreviewing(true)
    setFormError(null)
    try {
      const result = await amemorixApi.previewCorrection({
        tenant,
        request_text: requestText.trim(),
        targets: selectedTargets,
      })
      setPlan(result)
      toast.success('已生成修改计划，请确认后执行')
    } catch (previewError) {
      setFormError(getApiErrorMessage(previewError, '生成修正计划失败'))
    } finally {
      setPreviewing(false)
    }
  }

  const execute = async () => {
    if (!plan?.plan_id || executing) return
    setExecuting(true)
    setFormError(null)
    try {
      await amemorixApi.executeCorrection(tenant, plan.plan_id)
      toast.success('修正已执行')
      setCreateOpen(false)
      setPlan(null)
      setSelectedKeys([])
      await Promise.all([loadCorrections(), loadRecycle(), loadCandidates()])
    } catch (executeError) {
      setFormError(getApiErrorMessage(executeError, '执行修正失败'))
    } finally {
      setExecuting(false)
    }
  }

  const restore = async () => {
    if (!restoreTarget) return
    setRestoring(true)
    try {
      await amemorixApi.restoreRecycle(tenant, restoreTarget.kind, restoreTarget.id)
      toast.success('已恢复')
      setRestoreTarget(null)
      await loadRecycle()
    } catch (restoreError) {
      toast.error(getApiErrorMessage(restoreError, '恢复失败'))
    } finally {
      setRestoring(false)
    }
  }

  const purge = async () => {
    setPurging(true)
    try {
      await amemorixApi.purgeRecycle(tenant)
      toast.success('清理完成')
      setPurgeConfirm(false)
      await loadRecycle()
    } catch (purgeError) {
      toast.error(getApiErrorMessage(purgeError, '清理失败'))
    } finally {
      setPurging(false)
    }
  }

  const rollback = async () => {
    if (!rollbackTarget) return
    setRollingBack(true)
    try {
      await amemorixApi.rollbackCorrection(tenant, rollbackTarget.kind, rollbackTarget.id)
      toast.success('已回滚')
      setRollbackTarget(null)
      await Promise.all([loadCorrections(), loadRecycle()])
    } catch (rollbackError) {
      toast.error(getApiErrorMessage(rollbackError, '回滚失败'))
    } finally {
      setRollingBack(false)
    }
  }

  return (
    <div className="space-y-3">
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle className="text-base">回收站</CardTitle>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => void loadRecycle()} disabled={recycleLoading}>
              <RefreshCw className={cn('h-4 w-4', recycleLoading && 'animate-spin')} />
              刷新
            </Button>
            <Button variant="destructive" size="sm" onClick={() => setPurgeConfirm(true)} disabled={purging}>
              <Trash2 className="h-4 w-4" />
              永久清理
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-muted-foreground">
            展示当前会话可恢复的删除操作与已撤回事实；永久清理会跨会话清理超过 24 小时的回收记录，且无法恢复。
          </p>
          {recycleError && <ErrorBlock message={recycleError} onRetry={() => void loadRecycle()} retrying={recycleLoading} />}
          {recycleLoading && recycleItems.length === 0 ? (
            <LoadingBlock label="正在加载回收站…" rows={2} />
          ) : recycleItems.length === 0 ? (
            <EmptyBlock title="回收站为空" description="删除的记忆或撤回的事实会先进入回收站。" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>类型</TableHead>
                  <TableHead className="min-w-[280px]">内容</TableHead>
                  <TableHead>条目</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>时间</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {recycleItems.map((row) => (
                  <TableRow key={`${row.kind}:${row.id}`}>
                    <TableCell>
                      <Badge variant="outline">{row.kind === 'fact' ? '事实' : '删除'}</Badge>
                    </TableCell>
                    <TableCell>
                      <div className="font-medium">{row.title || '—'}</div>
                      <div className="line-clamp-2 text-xs text-muted-foreground">{row.summary || '—'}</div>
                    </TableCell>
                    <TableCell className="tabular-nums">{row.count}</TableCell>
                    <TableCell className="text-xs">{row.status || '—'}</TableCell>
                    <TableCell className="text-xs">{formatTime(row.created_at)}</TableCell>
                    <TableCell>
                      <div className="flex justify-end">
                        <Button variant="ghost" size="sm" onClick={() => setRestoreTarget(row)}>
                          <RotateCcw className="h-3.5 w-3.5" />
                          恢复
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
          <CardTitle className="text-base">修正记录</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Select value={correctionKind || 'all'} onValueChange={(value) => setCorrectionKind(value === 'all' ? '' : value)}>
              <SelectTrigger className="w-32">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部</SelectItem>
                <SelectItem value="feedback">反馈纠错</SelectItem>
                <SelectItem value="plan">模糊修正</SelectItem>
              </SelectContent>
            </Select>
            <Button variant="outline" size="sm" onClick={() => void loadCorrections()} disabled={correctionLoading}>
              <RefreshCw className={cn('h-4 w-4', correctionLoading && 'animate-spin')} />
              刷新
            </Button>
            <Button size="sm" onClick={openCreate}>
              <PencilLine className="h-4 w-4" />
              新建修正
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-muted-foreground">
            展示反馈纠错与批量修正计划；执行后的计划可在回滚状态允许时撤销。
          </p>
          {correctionError && (
            <ErrorBlock message={correctionError} onRetry={() => void loadCorrections()} retrying={correctionLoading} />
          )}
          {correctionLoading && corrections.length === 0 ? (
            <LoadingBlock label="正在加载修正记录…" rows={2} />
          ) : corrections.length === 0 ? (
            <EmptyBlock title="没有纠正记录" description="反馈纠错或执行批量修正后会出现在这里。" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>类型</TableHead>
                  <TableHead className="min-w-[280px]">内容</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>回滚</TableHead>
                  <TableHead>时间</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {corrections.map((row) => (
                  <TableRow key={`${row.kind}:${row.id}`}>
                    <TableCell>
                      <Badge variant="outline">{row.kind === 'feedback' ? '反馈' : '修正'}</Badge>
                    </TableCell>
                    <TableCell>
                      <div className="font-medium">{row.title || '—'}</div>
                      <div className="text-xs text-muted-foreground">{row.decision || '—'}</div>
                    </TableCell>
                    <TableCell className="text-xs">{row.status || '—'}</TableCell>
                    <TableCell className="text-xs">{row.rollback_status || '—'}</TableCell>
                    <TableCell className="text-xs">{formatTime(row.updated_at || row.created_at)}</TableCell>
                    <TableCell>
                      <div className="flex justify-end">
                        <Button variant="ghost" size="sm" onClick={() => setRollbackTarget(row)}>
                          <RotateCcw className="h-3.5 w-3.5" />
                          回滚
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

      <Dialog
        open={createOpen}
        onOpenChange={(next) => {
          if (!previewing && !executing) setCreateOpen(next)
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>修正所选记忆</DialogTitle>
            <DialogDescription>
              AI 会根据所选段落/关系生成修改计划；确认后才写入。已选 {selectedTargets.length} 条。
            </DialogDescription>
          </DialogHeader>

          {formError && (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}

          <div className="space-y-2">
            <Label className="text-xs">选择记忆</Label>
            <div className="flex gap-2">
              <Input
                value={candidateQueryDraft}
                placeholder="搜索段落内容或关系"
                onChange={(event) => setCandidateQueryDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') setCandidateQuery(candidateQueryDraft.trim())
                }}
              />
              <Button variant="outline" onClick={() => setCandidateQuery(candidateQueryDraft.trim())}>
                <Search className="h-4 w-4" />
                搜索
              </Button>
            </div>
            {candidateError && <ErrorBlock message={candidateError} onRetry={() => void loadCandidates()} retrying={candidateLoading} />}
            {candidateLoading ? (
              <LoadingBlock label="正在加载可修正记忆…" rows={3} />
            ) : candidates.length === 0 ? (
              <EmptyBlock title="没有可修正的记忆" description="只有段落和关系可以批量修正。" />
            ) : (
              <div className="max-h-[260px] space-y-1.5 overflow-auto rounded-md border p-2">
                {candidates.map((row) => {
                  const key = recordKey(row)
                  return (
                    <label key={key} className="flex cursor-pointer items-start gap-2 rounded-md p-1.5 hover:bg-muted/60">
                      <Checkbox
                        checked={selectedKeys.includes(key)}
                        onCheckedChange={() => toggleCandidate(key)}
                        className="mt-0.5"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-1.5">
                          <Badge variant="outline">{TYPE_LABELS[row.type] ?? row.type}</Badge>
                          <span className="text-xs text-muted-foreground">{row.id.slice(0, 10)}</span>
                        </span>
                        <span className="mt-0.5 block truncate text-sm" title={row.title}>
                          {row.title || '—'}
                        </span>
                      </span>
                    </label>
                  )
                })}
              </div>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="correction-request">修改内容</Label>
            <Textarea
              id="correction-request"
              rows={4}
              value={requestText}
              placeholder="描述要怎样修改，例如：把出生地改为杭州，并补上时间"
              onChange={(event) => {
                setRequestText(event.target.value)
                setPlan(null)
              }}
            />
          </div>

          {plan && (
            <div className="rounded-lg border bg-muted/30">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2 text-xs">
                <span className="font-semibold">修改计划 {plan.plan_id}</span>
                <Badge variant="outline">置信度 {Number(plan.plan?.confidence ?? 0).toFixed(2)}</Badge>
              </div>
              {plan.preview.reason && (
                <p className="border-b px-3 py-2 text-xs text-muted-foreground">{plan.preview.reason}</p>
              )}
              <div className="divide-y">
                {plan.preview.operations.map((operation, index) => (
                  <div key={index} className="flex items-start gap-2 px-3 py-2">
                    <Badge variant={operation.action === 'mark_superseded' ? 'secondary' : 'default'}>
                      {ACTION_LABELS[operation.action] ?? operation.action}
                    </Badge>
                    <div className="min-w-0 flex-1">
                      <p className="break-words text-sm">{operation.text || operation.hash || '—'}</p>
                      {operation.reason && (
                        <p className="mt-0.5 break-words text-2xs text-muted-foreground">{operation.reason}</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>
              <div className="border-t px-3 py-2 text-2xs text-muted-foreground">
                候选 {plan.preview.candidates.length} 条 · 操作 {plan.preview.operations.length} 项
              </div>
              {plan.preview.cascade_preview && (
                <details className="border-t px-3 py-2">
                  <summary className="cursor-pointer text-xs font-medium">级联预览</summary>
                  <div className="mt-2">
                    <JsonView value={plan.preview.cascade_preview} maxHeight="12rem" />
                  </div>
                </details>
              )}
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)} disabled={previewing || executing}>
              取消
            </Button>
            <Button variant="outline" onClick={() => void preview()} disabled={previewing || executing}>
              {previewing ? '生成中…' : '生成计划'}
            </Button>
            <Button onClick={() => void execute()} disabled={!plan || executing}>
              {executing ? '执行中…' : '确认执行'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(restoreTarget)}
        onOpenChange={(next) => {
          if (!next) setRestoreTarget(null)
        }}
        title="恢复记忆"
        description={`确认恢复「${restoreTarget?.title ?? ''}」？`}
        confirmLabel="恢复"
        loading={restoring}
        onConfirm={() => void restore()}
      />

      <ConfirmDialog
        open={purgeConfirm}
        onOpenChange={setPurgeConfirm}
        title="永久清理回收站"
        description="将永久清理超过 24 小时的已删除记忆与撤回事实，且无法恢复。确认继续？"
        confirmLabel="永久清理"
        destructive
        loading={purging}
        onConfirm={() => void purge()}
      />

      <ConfirmDialog
        open={Boolean(rollbackTarget)}
        onOpenChange={(next) => {
          if (!next) setRollbackTarget(null)
        }}
        title="回滚修正"
        description={`确认回滚「${rollbackTarget?.title ?? ''}」？回滚结果以服务端返回为准。`}
        confirmLabel="回滚"
        loading={rollingBack}
        onConfirm={() => void rollback()}
      />
    </div>
  )
}
