import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, Eye, RefreshCw } from 'lucide-react'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { formatNumber, formatTime } from '@/components/ai/format'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  aiChatApi,
  type ChatModelTrace,
  type ChatPlannerSample,
  type ChatReplyGate,
  type ChatSessionDigest,
  type ChatSessionSaveResult,
  type ChatSessionSettings,
  type ChatTenant,
  type ChatTrace,
} from '@/lib/api/ai'
import { cn } from '@/lib/utils'
import { ModelTraceDialog } from './ModelTraceDialog'
import { SessionPanel } from './SessionPanel'
import { TenantPicker } from './TenantPicker'

type TabKey = 'session' | 'planner' | 'gate' | 'trace' | 'model'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'session', label: '会话设置' },
  { key: 'planner', label: 'Planner' },
  { key: 'gate', label: '主动接话门控' },
  { key: 'trace', label: '轮次追踪' },
  { key: 'model', label: '模型快照' },
]

const PAGE_SIZE = 20

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function featureText(features: Record<string, unknown> | undefined, key: string): string {
  const value = features?.[key]
  return value === undefined || value === null ? '—' : String(value)
}

function traceInjected(trace: Pick<ChatTrace, 'injected'>): string {
  const injected = trace.injected ?? {}
  const parts: string[] = []
  if (injected.style) parts.push('风格')
  if (Array.isArray(injected.jargon) && injected.jargon.length) parts.push(`黑话 ${injected.jargon.length}`)
  if (Array.isArray(injected.expressions) && injected.expressions.length) {
    parts.push(`表达 ${injected.expressions.length}`)
  }
  const chars = isRecord(injected.chars) ? injected.chars : null
  if (chars && typeof chars.total === 'number' && chars.total) parts.push(`共 ${chars.total} 字`)
  return parts.join(' · ') || '无注入'
}

function traceBudget(trace: Pick<ChatTrace, 'budget'>): string {
  const budget = trace.budget ?? {}
  const parts: string[] = []
  if (budget.max_context_size !== undefined) parts.push(`历史 ${budget.max_context_size} 条`)
  if (budget.memory_chars !== undefined) parts.push(`长期记忆与学习 ${budget.memory_chars} 字`)
  if (budget.tools !== undefined) parts.push(`工具 ${budget.tools}`)
  if (budget.plan_action) parts.push(`规划 ${String(budget.plan_action)}`)
  return parts.join(' · ') || '—'
}

function traceSend(trace: Pick<ChatTrace, 'budget'>): string {
  const send = isRecord(trace.budget?.send) ? trace.budget.send : null
  if (!send) return '未发送'
  const failedIndex = send.failed_index
  const sentParts = Number(send.sent_parts ?? 0)
  const totalParts = Number(send.total_parts ?? 0)
  const status =
    failedIndex !== null && failedIndex !== undefined
      ? `第 ${Number(failedIndex) + 1} 段失败`
      : send.cancelled
        ? '发送前取消'
        : sentParts < totalParts
          ? '部分送达'
          : '已送达'
  return `${status} · ${sentParts}/${totalParts} 段 · ${Number(send.send_ms ?? 0)} ms`
}

function traceStages(trace: ChatTrace): Array<Record<string, unknown>> {
  const stages = trace.budget?.stages
  return Array.isArray(stages) ? stages.filter(isRecord) : []
}

function Pager({
  page,
  count,
  onChange,
}: {
  page: number
  count: number
  onChange: (page: number) => void
}) {
  const pages = Math.max(1, Math.ceil(count / PAGE_SIZE))
  return (
    <div className="flex items-center justify-end gap-2">
      <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        <ChevronLeft className="h-4 w-4" />
        上一页
      </Button>
      <span className="text-xs text-muted-foreground">
        {page} / {pages}
      </span>
      <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onChange(page + 1)}>
        下一页
        <ChevronRight className="h-4 w-4" />
      </Button>
    </div>
  )
}

function PlannerView({
  samples,
  loading,
  error,
  onRetry,
}: {
  samples: ChatPlannerSample[]
  loading: boolean
  error: string | null
  onRetry: () => void
}) {
  const [page, setPage] = useState(1)
  useEffect(() => setPage(1), [samples])
  if (loading) return <LoadingBlock label="正在加载 Planner 样本…" rows={3} />
  if (error) return <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />
  if (samples.length === 0) {
    return <EmptyBlock title="暂无规划样本" description="Planner 每次调用会记录首轮动作；产生对话后这里会出现样本。" />
  }
  const replies = samples.filter((row) => row.label === 1).length
  const rows = samples.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
  return (
    <div className="space-y-3">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Planner 样本</CardTitle>
          <p className="text-xs text-muted-foreground">
            回复 {replies} 条，不回复 {samples.length - replies} 条。label 为 1 表示决定回复。
          </p>
        </CardHeader>
        <CardContent className="space-y-3">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>时间</TableHead>
                <TableHead>触发</TableHead>
                <TableHead>动作</TableHead>
                <TableHead>标签</TableHead>
                <TableHead>消息数</TableHead>
                <TableHead>历史条数</TableHead>
                <TableHead>问句</TableHead>
                <TableHead className="min-w-[140px]">模型</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.id}>
                  <TableCell className="text-xs">{formatTime(row.created_at)}</TableCell>
                  <TableCell>{row.trigger_kind || '—'}</TableCell>
                  <TableCell>{row.action || '—'}</TableCell>
                  <TableCell>
                    <Badge variant={row.label ? 'default' : 'secondary'}>{row.label ? '回复' : '不回复'}</Badge>
                  </TableCell>
                  <TableCell>{featureText(row.features, 'message_count')}</TableCell>
                  <TableCell>{featureText(row.features, 'history_len')}</TableCell>
                  <TableCell>{featureText(row.features, 'has_question')}</TableCell>
                  <TableCell className="max-w-[220px] truncate" title={row.model}>
                    {row.model || '—'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {samples.length > PAGE_SIZE && <Pager page={page} count={samples.length} onChange={setPage} />}
        </CardContent>
      </Card>
    </div>
  )
}

function GateView({
  gate,
  loading,
  error,
  onRetry,
}: {
  gate: ChatReplyGate | null
  loading: boolean
  error: string | null
  onRetry: () => void
}) {
  if (loading && !gate) return <LoadingBlock label="正在加载门控观察…" rows={3} />
  if (error && !gate) return <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />
  if (!gate) return <EmptyBlock title="暂无门控数据" description="收到普通群消息后会生成接话概率观察。" />
  const proactive = gate.proactive.switch
  return (
    <div className="space-y-3">
      {error && <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />}
      <Card>
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle className="text-base">主动接话门控</CardTitle>
            <Badge variant={gate.calibrated ? 'default' : 'secondary'}>
              {gate.calibrated ? '已校准' : '未校准'}
            </Badge>
            <Badge variant={proactive === true ? 'default' : 'secondary'}>
              本群{proactive === null ? '未设置' : proactive ? '启用' : '未启用'}
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            普通群消息按发布先验计算 reply 概率；1 小时窗口累计预计回复与实际回复，状态只在内存中。
          </p>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-2 rounded-lg bg-muted/40 p-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <span>群级开关：{proactive === null ? '未设置' : proactive ? '开启' : '关闭'}</span>
            <span>talk_value：{gate.proactive.talk_value.toFixed(2)}</span>
            <span>待处理：{gate.backoff.pending}</span>
            <span>退避：{Math.round(gate.backoff.delay_seconds)} 秒</span>
            <span>评分轮次：{gate.window.scored_rounds}</span>
            <span>
              预计回复 {formatNumber(gate.window.expected_replies)}（主动{' '}
              {formatNumber(gate.window.expected_proactive)} / 强制 {formatNumber(gate.window.expected_forced)}）
            </span>
            <span>窗口内实际回复：{gate.window.actual_replies}</span>
            <span>窗口：{Math.round(gate.window.window_seconds / 60)} 分钟</span>
          </div>

          <div>
            <div className="mb-1.5 text-xs font-medium text-muted-foreground">概率分布</div>
            {gate.distribution.length === 0 ? (
              <p className="text-sm text-muted-foreground">暂无分布数据</p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {gate.distribution.map((bucket) => (
                  <Badge key={bucket.bucket} variant="outline">
                    {bucket.bucket}：{bucket.count}
                  </Badge>
                ))}
              </div>
            )}
          </div>

          {gate.observations.length === 0 ? (
            <EmptyBlock title="暂无门控观察" description="收到普通群消息后生成。" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>时间</TableHead>
                  <TableHead>概率</TableHead>
                  <TableHead>阈值</TableHead>
                  <TableHead>判定</TableHead>
                  <TableHead>预计 / 目标</TableHead>
                  <TableHead>保留比例</TableHead>
                  <TableHead>待处理</TableHead>
                  <TableHead>近 5 分钟</TableHead>
                  <TableHead>自己占比</TableHead>
                  <TableHead>距上次发言</TableHead>
                  <TableHead>问句</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {gate.observations.map((row, index) => (
                  <TableRow key={`${row.occurred_at}-${index}`}>
                    <TableCell className="text-xs">{formatTime(row.occurred_at)}</TableCell>
                    <TableCell>{formatNumber(row.probability)}</TableCell>
                    <TableCell>{formatNumber(row.threshold)}</TableCell>
                    <TableCell>
                      <Badge variant={row.would_trigger ? 'default' : 'secondary'}>
                        {row.would_trigger ? '放行' : '等待'}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {formatNumber(row.expected_replies)} / {formatNumber(row.target_replies)}
                    </TableCell>
                    <TableCell>{formatNumber(row.keep_ratio)}</TableCell>
                    <TableCell>{featureText(row.features, 'pending_count')}</TableCell>
                    <TableCell>{featureText(row.features, 'recent_message_count')}</TableCell>
                    <TableCell>{formatNumber(featureText(row.features, 'recent_self_ratio'))}</TableCell>
                    <TableCell>{featureText(row.features, 'seconds_since_bot_message')}</TableCell>
                    <TableCell>{featureText(row.features, 'has_question_mark')}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function TraceView({
  traces,
  loading,
  error,
  onRetry,
  onDetail,
}: {
  traces: ChatTrace[]
  loading: boolean
  error: string | null
  onRetry: () => void
  onDetail: (trace: ChatTrace) => void
}) {
  const [page, setPage] = useState(1)
  useEffect(() => setPage(1), [traces])
  if (loading) return <LoadingBlock label="正在加载轮次追踪…" rows={3} />
  if (error) return <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />
  if (traces.length === 0) {
    return <EmptyBlock title="暂无轮次追踪" description="每轮对话生成一条记录，包含 Planner、回复生成与发送阶段。" />
  }
  const rows = traces.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">轮次追踪</CardTitle>
        <p className="text-xs text-muted-foreground">总耗时包含各阶段，不重复相加；追踪有保留期限。</p>
      </CardHeader>
      <CardContent className="space-y-3">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>时间</TableHead>
              <TableHead>触发</TableHead>
              <TableHead className="min-w-[180px]">请求</TableHead>
              <TableHead className="min-w-[150px]">注入</TableHead>
              <TableHead className="min-w-[180px]">预算</TableHead>
              <TableHead className="min-w-[150px]">发送</TableHead>
              <TableHead>提供方</TableHead>
              <TableHead>耗时</TableHead>
              <TableHead>错误</TableHead>
              <TableHead className="text-right">详情</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.id}>
                <TableCell className="text-xs">{formatTime(row.created_at)}</TableCell>
                <TableCell>{row.trigger_kind || '—'}</TableCell>
                <TableCell className="max-w-[240px] truncate" title={row.request_preview}>
                  {row.request_preview || '—'}
                </TableCell>
                <TableCell className="max-w-[180px] truncate" title={traceInjected(row)}>
                  {traceInjected(row)}
                </TableCell>
                <TableCell className="max-w-[220px] truncate" title={traceBudget(row)}>
                  {traceBudget(row)}
                </TableCell>
                <TableCell className="max-w-[200px] truncate" title={traceSend(row)}>
                  {traceSend(row)}
                </TableCell>
                <TableCell>{row.provider || '—'}</TableCell>
                <TableCell>{row.latency_ms} ms</TableCell>
                <TableCell className="max-w-[160px] truncate text-destructive" title={row.error}>
                  {row.error || '—'}
                </TableCell>
                <TableCell>
                  <div className="flex justify-end">
                    <Button variant="ghost" size="sm" onClick={() => onDetail(row)}>
                      <Eye className="h-3.5 w-3.5" />
                      详情
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {traces.length > PAGE_SIZE && <Pager page={page} count={traces.length} onChange={setPage} />}
      </CardContent>
    </Card>
  )
}

function ModelTraceView({
  traces,
  loading,
  error,
  onRetry,
  onOpen,
}: {
  traces: ChatModelTrace[]
  loading: boolean
  error: string | null
  onRetry: () => void
  onOpen: (path: string) => void
}) {
  if (loading) return <LoadingBlock label="正在加载模型快照…" rows={3} />
  if (error) return <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />
  if (traces.length === 0) {
    return <EmptyBlock title="暂无模型快照" description="模型调用开启追踪后，会在这里保存完整请求与思考记录。" />
  }
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">模型快照</CardTitle>
        <p className="text-xs text-muted-foreground">一次处理一条记录，可阅读完整请求、思考与输出。</p>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>时间</TableHead>
              <TableHead>类型</TableHead>
              <TableHead className="min-w-[160px]">提供方 / 模型</TableHead>
              <TableHead>任务</TableHead>
              <TableHead>轮次</TableHead>
              <TableHead>耗时</TableHead>
              <TableHead>状态</TableHead>
              <TableHead className="min-w-[200px]">思考摘要</TableHead>
              <TableHead className="text-right">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {traces.map((row) => (
              <TableRow key={row.path}>
                <TableCell className="text-xs">{formatTime(row.created_at)}</TableCell>
                <TableCell>{row.category}</TableCell>
                <TableCell className="max-w-[200px] truncate" title={row.output_title || row.model_name}>
                  {row.output_title || `${row.provider} / ${row.model_name}`}
                </TableCell>
                <TableCell>{row.task || '—'}</TableCell>
                <TableCell className="max-w-[130px] truncate" title={row.turn_id}>
                  {row.turn_id || '—'}
                </TableCell>
                <TableCell>{row.duration_ms} ms</TableCell>
                <TableCell>
                  <Badge variant={row.status === 'failed' ? 'destructive' : 'secondary'}>
                    {row.status === 'failed' ? '失败' : row.status || '完成'}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-[260px] truncate" title={row.reasoning_preview}>
                  {row.reasoning_preview || row.reply_preview || '—'}
                </TableCell>
                <TableCell>
                  <div className="flex justify-end">
                    <Button variant="ghost" size="sm" onClick={() => onOpen(row.path)}>
                      <Eye className="h-3.5 w-3.5" />
                      查看
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

export default function ChatReplyPage() {
  const [tenants, setTenants] = useState<ChatTenant[]>([])
  const [tenantsLoading, setTenantsLoading] = useState(true)
  const [tenantsError, setTenantsError] = useState<string | null>(null)
  const [tenant, setTenant] = useState('')
  const tenantRef = useRef('')

  const [tab, setTab] = useState<TabKey>('session')

  const [session, setSession] = useState<ChatSessionSettings | null>(null)
  const [sessionLoading, setSessionLoading] = useState(false)
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [digest, setDigest] = useState<ChatSessionDigest | null>(null)
  const [digestError, setDigestError] = useState<string | null>(null)

  const [planner, setPlanner] = useState<ChatPlannerSample[]>([])
  const [plannerLoading, setPlannerLoading] = useState(false)
  const [plannerError, setPlannerError] = useState<string | null>(null)

  const [gate, setGate] = useState<ChatReplyGate | null>(null)
  const [gateLoading, setGateLoading] = useState(false)
  const [gateError, setGateError] = useState<string | null>(null)

  const [traces, setTraces] = useState<ChatTrace[]>([])
  const [tracesLoading, setTracesLoading] = useState(false)
  const [tracesError, setTracesError] = useState<string | null>(null)
  const [traceDetail, setTraceDetail] = useState<ChatTrace | null>(null)

  const [modelTraces, setModelTraces] = useState<ChatModelTrace[]>([])
  const [modelTracesLoading, setModelTracesLoading] = useState(false)
  const [modelTracesError, setModelTracesError] = useState<string | null>(null)
  const [modelTracePath, setModelTracePath] = useState<string | null>(null)

  const [refreshing, setRefreshing] = useState(false)

  const selectTenant = (next: string) => {
    tenantRef.current = next
    setTenant(next)
  }

  const loadTenants = async () => {
    setTenantsLoading(true)
    setTenantsError(null)
    try {
      const list = await aiChatApi.tenants()
      setTenants(list)
      if (!tenantRef.current) {
        selectTenant(list[0]?.tenant ?? '')
      } else if (!list.some((item) => item.tenant === tenantRef.current)) {
        selectTenant(list[0]?.tenant ?? '')
      }
    } catch (loadError) {
      setTenantsError(getApiErrorMessage(loadError, '加载聊天会话失败'))
    } finally {
      setTenantsLoading(false)
    }
  }

  const loadSession = async (target: string) => {
    setSessionLoading(true)
    setSessionError(null)
    try {
      const data = await aiChatApi.getSession(target)
      if (target !== tenantRef.current) return
      setSession(data)
    } catch (loadError) {
      if (target !== tenantRef.current) return
      setSession(null)
      setSessionError(getApiErrorMessage(loadError, '加载会话设置失败'))
    } finally {
      if (target === tenantRef.current) setSessionLoading(false)
    }
  }

  const loadDigest = async (target: string) => {
    setDigestError(null)
    try {
      const data = await aiChatApi.getSessionDigest(target)
      if (target !== tenantRef.current) return
      setDigest(data.digest)
    } catch (loadError) {
      if (target !== tenantRef.current) return
      setDigest(null)
      setDigestError(getApiErrorMessage(loadError, '加载会话概况失败'))
    }
  }

  const loadPlanner = async (target: string) => {
    setPlannerLoading(true)
    setPlannerError(null)
    try {
      const items = await aiChatApi.listPlannerSamples(target)
      if (target !== tenantRef.current) return
      setPlanner(items)
    } catch (loadError) {
      if (target !== tenantRef.current) return
      setPlannerError(getApiErrorMessage(loadError, '加载 Planner 样本失败'))
    } finally {
      if (target === tenantRef.current) setPlannerLoading(false)
    }
  }

  const loadGate = async (target: string) => {
    setGateLoading(true)
    setGateError(null)
    try {
      const data = await aiChatApi.getReplyGate(target)
      if (target !== tenantRef.current) return
      setGate(data)
    } catch (loadError) {
      if (target !== tenantRef.current) return
      setGateError(getApiErrorMessage(loadError, '加载门控观察失败'))
    } finally {
      if (target === tenantRef.current) setGateLoading(false)
    }
  }

  const loadTraces = async (target: string) => {
    setTracesLoading(true)
    setTracesError(null)
    try {
      const items = await aiChatApi.listTraces(target)
      if (target !== tenantRef.current) return
      setTraces(items)
    } catch (loadError) {
      if (target !== tenantRef.current) return
      setTracesError(getApiErrorMessage(loadError, '加载轮次追踪失败'))
    } finally {
      if (target === tenantRef.current) setTracesLoading(false)
    }
  }

  const loadModelTraces = async (target: string) => {
    setModelTracesLoading(true)
    setModelTracesError(null)
    try {
      const items = await aiChatApi.listModelTraces(target)
      if (target !== tenantRef.current) return
      setModelTraces(items)
    } catch (loadError) {
      if (target !== tenantRef.current) return
      setModelTracesError(getApiErrorMessage(loadError, '加载模型快照失败'))
    } finally {
      if (target === tenantRef.current) setModelTracesLoading(false)
    }
  }

  const loadTab = async (key: TabKey, target: string) => {
    if (key === 'session') {
      await Promise.all([loadSession(target), loadDigest(target)])
    } else if (key === 'planner') await loadPlanner(target)
    else if (key === 'gate') await loadGate(target)
    else if (key === 'trace') await loadTraces(target)
    else if (key === 'model') await loadModelTraces(target)
  }

  useEffect(() => {
    void loadTenants()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    tenantRef.current = tenant
    if (!tenant) {
      setSession(null)
      setDigest(null)
      setPlanner([])
      setGate(null)
      setTraces([])
      setModelTraces([])
      return
    }
    setSession(null)
    setDigest(null)
    setPlanner([])
    setGate(null)
    setTraces([])
    setModelTraces([])
    // 当前标签页的数据由 [tenant, tab] 效果加载，避免重复请求。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant])

  useEffect(() => {
    tenantRef.current = tenant
    if (!tenant) return
    void loadTab(tab, tenant)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, tab])

  const refresh = async () => {
    setRefreshing(true)
    try {
      await loadTenants()
      const target = tenantRef.current
      if (target) await loadTab(tab, target)
    } finally {
      setRefreshing(false)
    }
  }

  const handleSessionSaved = (result: ChatSessionSaveResult) => {
    // 保存期间可能已切换会话，旧结果不得覆盖新会话设置。
    if (result.settings.tenant !== tenantRef.current) return
    setSession(result.settings)
    const target = tenantRef.current
    if (!target) return
    void loadDigest(target)
    if (result.history_cleared) void loadTenants()
  }

  const header = (
    <AiPageHeader
      title="接话与运行"
      subtitle="观察会话、Planner、门控与模型思考，并按会话调整回复方式。"
      actions={
        <Button variant="outline" onClick={() => void refresh()} disabled={refreshing || tenantsLoading}>
          <RefreshCw className={cn('h-4 w-4', (refreshing || tenantsLoading) && 'animate-spin')} />
          {refreshing ? '刷新中…' : '刷新数据'}
        </Button>
      }
    />
  )

  const toolbar = (
    <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
      <TenantPicker
        tenants={tenants}
        value={tenant}
        onChange={selectTenant}
        loading={tenantsLoading}
      />
      <TabButtonGroup
        value={tab}
        onValueChange={(value) => setTab(value as TabKey)}
        className="w-full sm:w-auto"
        options={TABS.map((item) => ({ value: item.key, label: item.label }))}
      />
    </div>
  )

  let content: ReactNode
  if (tenantsLoading && tenants.length === 0) {
    content = <LoadingBlock label="正在加载聊天会话…" rows={4} />
  } else if (tenantsError && tenants.length === 0) {
    content = <ErrorBlock message={tenantsError} onRetry={() => void loadTenants()} retrying={tenantsLoading} />
  } else if (tenants.length === 0) {
    content = (
      <EmptyBlock
        title="暂无会话记录"
        description="收到聊天消息后，这里会按会话列出 Planner、门控与轮次追踪。"
      />
    )
  } else if (!tenant) {
    content = <EmptyBlock title="请选择会话" description="从上方会话选择器中选择一个会话开始查看。" />
  } else {
    content = (
      <div className="space-y-4">
        {tenantsError && <ErrorBlock message={tenantsError} onRetry={() => void loadTenants()} retrying={tenantsLoading} />}
        {tab === 'session' && (
          <SessionPanel
            tenant={tenant}
            settings={session}
            digest={digest}
            digestError={digestError}
            loading={sessionLoading}
            error={sessionError}
            onRetry={() => void loadSession(tenant)}
            onSaved={handleSessionSaved}
          />
        )}
        {tab === 'planner' && (
          <PlannerView
            samples={planner}
            loading={plannerLoading}
            error={plannerError}
            onRetry={() => void loadPlanner(tenant)}
          />
        )}
        {tab === 'gate' && (
          <GateView
            gate={gate}
            loading={gateLoading}
            error={gateError}
            onRetry={() => void loadGate(tenant)}
          />
        )}
        {tab === 'trace' && (
          <TraceView
            traces={traces}
            loading={tracesLoading}
            error={tracesError}
            onRetry={() => void loadTraces(tenant)}
            onDetail={setTraceDetail}
          />
        )}
        {tab === 'model' && (
          <ModelTraceView
            traces={modelTraces}
            loading={modelTracesLoading}
            error={modelTracesError}
            onRetry={() => void loadModelTraces(tenant)}
            onOpen={setModelTracePath}
          />
        )}
      </div>
    )
  }

  return (
    <PinnedPage header={header} toolbar={toolbar}>
      {content}

      <Dialog open={Boolean(traceDetail)} onOpenChange={(next) => (!next ? setTraceDetail(null) : undefined)}>
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>轮次追踪详情</DialogTitle>
            <DialogDescription>
              {traceDetail ? `${formatTime(traceDetail.created_at)} · ${traceDetail.trigger_kind || '—'}` : ''}
            </DialogDescription>
          </DialogHeader>
          {traceDetail && (
            <div className="space-y-4 text-sm">
              <div className="grid gap-2 rounded-lg bg-muted/40 p-3 sm:grid-cols-2">
                <span>提供方：{traceDetail.provider || '—'}</span>
                <span>总耗时：{traceDetail.latency_ms} ms</span>
                <span>注入：{traceInjected(traceDetail)}</span>
                <span>预算：{traceBudget(traceDetail)}</span>
                <span>发送：{traceSend(traceDetail)}</span>
                <span className={traceDetail.error ? 'text-destructive' : ''}>
                  错误：{traceDetail.error || '—'}
                </span>
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">请求预览</div>
                <p className="whitespace-pre-wrap break-words rounded border bg-muted/30 p-3">
                  {traceDetail.request_preview || '—'}
                </p>
              </div>
              {traceStages(traceDetail).length > 0 && (
                <div>
                  <div className="mb-1 text-xs font-medium text-muted-foreground">阶段</div>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>阶段</TableHead>
                        <TableHead>提供方</TableHead>
                        <TableHead>耗时</TableHead>
                        <TableHead>结果</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {traceStages(traceDetail).map((stage, index) => (
                        <TableRow key={index}>
                          <TableCell>{String(stage.label ?? stage.kind ?? '—')}</TableCell>
                          <TableCell>{String(stage.provider ?? '—')}</TableCell>
                          <TableCell>{String(stage.duration_ms ?? '—')} ms</TableCell>
                          <TableCell className="text-xs">
                            {String(stage.error ?? '已完成')}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
              <details className="rounded-lg border p-3">
                <summary className="cursor-pointer font-medium">注入与预算 JSON</summary>
                <pre className="mt-2 max-h-72 overflow-auto text-xs">
                  {JSON.stringify({ injected: traceDetail.injected, budget: traceDetail.budget }, null, 2)}
                </pre>
              </details>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {modelTracePath && (
        <ModelTraceDialog
          open
          path={modelTracePath}
          onOpenChange={(next) => {
            if (!next) setModelTracePath(null)
          }}
        />
      )}
    </PinnedPage>
  )
}
