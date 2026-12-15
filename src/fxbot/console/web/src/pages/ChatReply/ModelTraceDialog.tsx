import { useEffect, useState } from 'react'
import { Brain } from 'lucide-react'

import { ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { formatNumber } from '@/components/ai/format'
import { Badge } from '@/components/ui/badge'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { getApiErrorMessage } from '@/lib/api/client'
import { aiChatApi } from '@/lib/api/ai'

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function asText(value: unknown): string {
  if (typeof value === 'string') return value
  if (value === undefined || value === null) return ''
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function contentText(content: unknown): string {
  if (typeof content === 'string') return content
  if (Array.isArray(content)) {
    return content
      .map((item) => {
        if (typeof item === 'string') return item
        if (isRecord(item)) return asText(item.text ?? item.content ?? item)
        return asText(item)
      })
      .filter(Boolean)
      .join('\n')
  }
  return asText(content)
}

interface ModelTraceDialogProps {
  open: boolean
  path: string | null
  onOpenChange: (open: boolean) => void
}

export function ModelTraceDialog({ open, path, onOpenChange }: ModelTraceDialogProps) {
  const [snapshot, setSnapshot] = useState<Record<string, unknown> | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    if (!path) return
    setLoading(true)
    setError(null)
    setSnapshot(null)
    try {
      const response = await aiChatApi.getModelTrace(path)
      setSnapshot(response.snapshot)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '读取模型快照失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (open && path) void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, path])

  const metadata = isRecord(snapshot?.metadata) ? snapshot.metadata : {}
  const outputItems = Array.isArray(snapshot?.output_items)
    ? snapshot.output_items.filter(isRecord)
    : []
  const attempts = Array.isArray(snapshot?.generation_attempts)
    ? snapshot.generation_attempts.filter(isRecord)
    : []
  const requestItems = Array.isArray(snapshot?.request_items)
    ? snapshot.request_items.filter(isRecord)
    : []

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>模型调用快照</DialogTitle>
          <DialogDescription className="break-all">{path}</DialogDescription>
        </DialogHeader>

        {loading ? (
          <LoadingBlock label="正在读取快照…" rows={4} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />
        ) : !snapshot ? (
          <p className="text-sm text-muted-foreground">快照内容为空。</p>
        ) : (
          <div className="space-y-5">
            <div className="grid gap-3 rounded-lg bg-muted/40 p-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <div className="text-2xs text-muted-foreground">提供方 / 模型</div>
                <div className="mt-0.5 text-sm font-medium">
                  {asText(metadata.provider) || '—'} / {asText(metadata.model_name) || '—'}
                </div>
              </div>
              <div>
                <div className="text-2xs text-muted-foreground">任务</div>
                <div className="mt-0.5 text-sm font-medium">{asText(metadata.task) || '—'}</div>
              </div>
              <div>
                <div className="text-2xs text-muted-foreground">轮次</div>
                <div className="mt-0.5 break-all text-sm font-medium">{asText(metadata.turn_id) || '—'}</div>
              </div>
              <div>
                <div className="text-2xs text-muted-foreground">耗时 / 状态</div>
                <div className="mt-0.5 text-sm font-medium">
                  {formatNumber(metadata.duration_ms, 0)} ms ·{' '}
                  {metadata.error ? <span className="text-destructive">失败</span> : '完成'}
                </div>
              </div>
            </div>

            {Boolean(metadata.error) && (
              <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
                {asText(metadata.error)}
              </div>
            )}

            <section className="space-y-2">
              <h4 className="flex items-center gap-2 text-sm font-semibold">
                <Brain className="h-4 w-4" />
                输出内容
              </h4>
              {outputItems.length === 0 ? (
                <p className="text-sm text-muted-foreground">本次调用没有记录输出条目。</p>
              ) : (
                <div className="space-y-2">
                  {outputItems.map((item, index) => {
                    const type = asText(item.type)
                    if (type === 'reasoning') {
                      return (
                        <div key={index} className="rounded-lg border bg-muted/30 p-3">
                          <div className="mb-1 text-2xs font-medium text-muted-foreground">思考</div>
                          <pre className="whitespace-pre-wrap break-words text-sm">{asText(item.text)}</pre>
                        </div>
                      )
                    }
                    if (type === 'message') {
                      return (
                        <div key={index} className="rounded-lg border bg-primary/5 p-3">
                          <div className="mb-1 text-2xs font-medium text-muted-foreground">正文</div>
                          <pre className="whitespace-pre-wrap break-words text-sm">{asText(item.text)}</pre>
                        </div>
                      )
                    }
                    if (type === 'function_call') {
                      return (
                        <div key={index} className="rounded-lg border p-3">
                          <div className="mb-1 text-2xs font-medium text-muted-foreground">
                            工具调用 · {asText(item.name) || '—'}
                          </div>
                          <pre className="whitespace-pre-wrap break-words text-xs">{asText(item.arguments)}</pre>
                        </div>
                      )
                    }
                    if (type === 'error') {
                      return (
                        <div key={index} className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
                          {asText(item.error)}
                        </div>
                      )
                    }
                    return (
                      <pre key={index} className="overflow-auto rounded-lg border bg-muted/30 p-3 text-xs">
                        {asText(item)}
                      </pre>
                    )
                  })}
                </div>
              )}
            </section>

            {attempts.length > 0 && (
              <section className="space-y-2">
                <h4 className="text-sm font-semibold">调用尝试</h4>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>提供方</TableHead>
                      <TableHead>模型</TableHead>
                      <TableHead>状态</TableHead>
                      <TableHead>耗时</TableHead>
                      <TableHead>用途</TableHead>
                      <TableHead>用量</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {attempts.map((attempt, index) => (
                      <TableRow key={index}>
                        <TableCell>{asText(attempt.provider) || '—'}</TableCell>
                        <TableCell className="break-all">{asText(attempt.model) || '—'}</TableCell>
                        <TableCell>
                          <Badge variant={attempt.status === 'failed' ? 'destructive' : 'secondary'}>
                            {asText(attempt.status) || '未知'}
                          </Badge>
                        </TableCell>
                        <TableCell>{formatNumber(attempt.duration_ms, 0)} ms</TableCell>
                        <TableCell>{asText(attempt.workflow_purpose) || '—'}</TableCell>
                        <TableCell className="max-w-[180px] truncate text-xs" title={asText(attempt.usage)}>
                          {asText(attempt.usage) || '—'}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </section>
            )}

            <section className="space-y-2">
              <h4 className="text-sm font-semibold">请求消息</h4>
              {requestItems.length === 0 ? (
                <p className="text-sm text-muted-foreground">没有记录请求消息。</p>
              ) : (
                <div className="max-h-64 space-y-2 overflow-y-auto rounded-lg border p-3">
                  {requestItems.map((item, index) => (
                    <div key={index} className="text-sm">
                      <span className="mr-2 text-2xs font-semibold uppercase text-muted-foreground">
                        {asText(item.role) || asText(item.type) || `#${index + 1}`}
                      </span>
                      <span className="whitespace-pre-wrap break-words">
                        {contentText(item.content ?? item.text ?? item)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <details className="rounded-lg border p-3">
              <summary className="cursor-pointer text-sm font-medium">原始快照 JSON</summary>
              <pre className="mt-2 max-h-80 overflow-auto text-xs">{JSON.stringify(snapshot, null, 2)}</pre>
            </details>
            <p className="text-xs text-muted-foreground">快照为只读文件，不能在此修改或删除。</p>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
