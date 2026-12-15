import { useEffect, useState } from 'react'
import { RefreshCw, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'

import { ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { JsonView } from '@/components/memory/json-view'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  amemorixApi,
  type AmemorixRuntime,
  type AmemorixStatus,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const RUNTIME_FIELDS: Array<{ key: string; label: string }> = [
  { key: 'data_dir', label: '数据目录' },
  { key: 'embedding_dimension', label: '嵌入维度' },
  { key: 'stored_vector_dimension', label: '已存向量维度' },
  { key: 'vector_rebuild_required', label: '需要重建向量' },
  { key: 'vector_rebuild_message', label: '向量重建提示' },
  { key: 'embedding_degraded', label: '嵌入降级' },
  { key: 'embedding_degraded_reason', label: '降级原因' },
  { key: 'relation_vectors_enabled', label: '关系向量' },
  { key: 'vector_pools_ready', label: '向量池就绪' },
  { key: 'vector_pools_effective_mode', label: '向量池模式' },
  { key: 'paragraph_vector_backfill_pending', label: '待回填段落' },
  { key: 'paragraph_vector_backfill_failed', label: '回填失败段落' },
  { key: 'auto_save', label: '自动保存' },
]

function valueText(value: unknown): string {
  if (value === undefined || value === null || value === '') return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

const INTEGRATION_LABELS: Record<string, string> = {
  enable_memory_query_tool: '记忆查询工具',
  enable_person_profile_query_tool: '人物画像查询工具',
  enable_person_profile_injection: '人物画像注入',
  heuristic_memory_recall_enabled: '启发式记忆召回',
}

export function StatusPanel({ tenant }: { tenant: string }) {
  const [status, setStatus] = useState<AmemorixStatus | null>(null)
  const [runtime, setRuntime] = useState<AmemorixRuntime | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selfChecking, setSelfChecking] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const [statusResult, runtimeResult] = await Promise.all([
        amemorixApi.status(tenant),
        amemorixApi.runtime(),
      ])
      setStatus(statusResult)
      setRuntime(runtimeResult)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载长期记忆运行状态失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant])

  const selfCheck = async () => {
    setSelfChecking(true)
    try {
      const result = await amemorixApi.selfCheck()
      if (result.success) toast.success('自检通过')
      else toast.warning('自检未通过，已降级')
      await load()
    } catch (checkError) {
      toast.error(getApiErrorMessage(checkError, '自检失败'))
    } finally {
      setSelfChecking(false)
    }
  }

  if (loading && !status) return <LoadingBlock label="正在加载运行状态…" rows={4} />
  if (error && !status) return <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />

  return (
    <div className="space-y-3">
      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle className="text-base">内核状态</CardTitle>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
              刷新
            </Button>
            <Button variant="outline" size="sm" onClick={() => void selfCheck()} disabled={selfChecking}>
              <ShieldCheck className="h-4 w-4" />
              {selfChecking ? '自检中…' : '重新自检'}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {status && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={status.available ? 'default' : 'destructive'}>
                  {status.available ? '内核可用' : '内核未就绪'}
                </Badge>
                <Badge variant={status.enabled ? 'secondary' : 'outline'}>
                  {status.enabled ? '插件已启用' : '插件未启用'}
                </Badge>
                {status.error && <span className="text-xs text-destructive">{status.error}</span>}
              </div>

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
                {[
                  ['段落', status.counts.paragraphs],
                  ['实体', status.counts.entities],
                  ['关系', status.counts.relations],
                  ['情景', status.counts.episodes],
                  ['事实', status.counts.facts],
                  ['人物', status.counts.persons],
                  ['画像', status.counts.profiles],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-lg border bg-muted/30 px-3 py-2">
                    <div className="text-xs text-muted-foreground">{label}</div>
                    <div className="text-lg font-semibold tabular-nums">{value}</div>
                  </div>
                ))}
              </div>

              <div>
                <div className="mb-1.5 text-xs font-medium text-muted-foreground">集成开关</div>
                <div className="flex flex-wrap gap-1.5">
                  {Object.entries(status.integration).map(([key, enabled]) => (
                    <Badge key={key} variant={enabled ? 'secondary' : 'outline'}>
                      {INTEGRATION_LABELS[key] ?? key}：{enabled ? '开' : '关'}
                    </Badge>
                  ))}
                </div>
              </div>

              {Object.keys(status.runtime).length > 0 && (
                <details className="rounded-lg border p-3">
                  <summary className="cursor-pointer text-sm font-medium">状态接口附加运行信息</summary>
                  <div className="mt-2">
                    <JsonView value={status.runtime} maxHeight="16rem" />
                  </div>
                </details>
              )}
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">运行时</CardTitle>
          <p className="text-xs text-muted-foreground">来自 /amemorix/runtime，不依赖当前会话。</p>
        </CardHeader>
        <CardContent className="space-y-3">
          {runtime ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={runtime.available ? 'default' : 'destructive'}>
                  {runtime.available ? '运行中' : '未就绪'}
                </Badge>
                {runtime.error && <span className="text-xs text-destructive">{runtime.error}</span>}
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {RUNTIME_FIELDS.map((field) => (
                  <div key={field.key} className="rounded-lg border bg-muted/30 px-3 py-2 text-sm">
                    <div className="text-xs text-muted-foreground">{field.label}</div>
                    <div className="mt-0.5 break-all">{valueText(runtime[field.key])}</div>
                  </div>
                ))}
              </div>
              <details className="rounded-lg border p-3">
                <summary className="cursor-pointer text-sm font-medium">完整运行时 JSON</summary>
                <div className="mt-2">
                  <JsonView value={runtime} maxHeight="20rem" />
                </div>
              </details>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">未获取到运行时信息。</p>
          )}
        </CardContent>
      </Card>


    </div>
  )
}
