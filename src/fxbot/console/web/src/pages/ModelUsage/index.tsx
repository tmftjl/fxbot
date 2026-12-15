import { useState } from 'react'
import { Activity, AlertTriangle, ArrowDownToLine, ArrowUpFromLine, RefreshCw } from 'lucide-react'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { PinnedPage, headerActionRowClass } from '@/components/layout/PinnedPage'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { MetricCard } from '@/components/stats/MetricCard'
import { SectionCard } from '@/components/stats/SectionCard'
import { useAsyncResource } from '@/components/stats/useAsyncResource'
import {
  formatDuration,
  formatMetric,
  formatPercent,
  localDay,
  taskLabel,
} from '@/components/stats/format'
import { statsApi } from '@/lib/api/stats'
import { getApiErrorMessage } from '@/lib/api/client'

export default function ModelUsagePage() {
  const [from, setFrom] = useState(() => localDay(-6))
  const [to, setTo] = useState(() => localDay())
  const [hours, setHours] = useState(24)

  const overview = useAsyncResource(
    (signal) => statsApi.overview({ from, to }, { signal }),
    [from, to],
  )
  const usage = useAsyncResource(
    (signal) => statsApi.modelUsage(hours, { signal }),
    [hours],
  )

  const tasks = usage.data?.tasks ?? []
  const failures = tasks.reduce((total, task) => total + task.failure_count, 0)
  const loading = overview.loading || usage.loading
  const refresh = () => {
    overview.reload()
    usage.reload()
  }

  const header = (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold tracking-tight">模型用量</h1>
        <p className="text-sm text-muted-foreground">
          查看模型调用次数、失败情况、Token 用量和按任务的调用分布。
        </p>
      </div>
      <div className={headerActionRowClass}>
        <Button type="button" variant="outline" onClick={refresh} disabled={loading}>
          <RefreshCw className={loading ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
          刷新
        </Button>
      </div>
    </div>
  )

  const toolbar = (
    <Card>
      <CardContent className="flex flex-wrap items-end gap-3 p-3 sm:p-4">
        <div className="w-44 shrink-0 space-y-1.5">
          <Label htmlFor="model-from">开始日期</Label>
          <Input
            id="model-from"
            type="date"
            value={from}
            max={to || undefined}
            onChange={(event) => setFrom(event.target.value)}
          />
        </div>
        <div className="w-44 shrink-0 space-y-1.5">
          <Label htmlFor="model-to">结束日期</Label>
          <Input
            id="model-to"
            type="date"
            value={to}
            min={from || undefined}
            onChange={(event) => setTo(event.target.value)}
          />
        </div>
        <div className="inline-flex h-9 items-center gap-1 rounded-md border border-border/60 bg-muted/40 p-0.5">
          {[7, 30, 90].map((days) => (
            <Button
              key={days}
              type="button"
              size="sm"
              variant={from === localDay(-(days - 1)) && to === localDay() ? 'default' : 'ghost'}
              className="h-full px-2.5 text-xs"
              onClick={() => {
                setFrom(localDay(-(days - 1)))
                setTo(localDay())
              }}
            >
              近 {days} 天
            </Button>
          ))}
        </div>
      </CardContent>
    </Card>
  )

  const metrics = overview.data?.metrics

  return (
    <PinnedPage header={header} toolbar={toolbar}>
      <SectionCard title="用量概览" description={`${from} 至 ${to} 的模型调用统计。`}>
        {overview.loading ? (
          <LoadingBlock label="正在加载模型用量…" rows={2} />
        ) : overview.error != null ? (
          <ErrorBlock
            title="模型用量加载失败"
            message={getApiErrorMessage(overview.error, '请确认统计服务可用后重试')}
            onRetry={overview.reload}
            retrying={overview.loading}
          />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="模型调用"
              value={formatMetric(metrics?.model_calls ?? null)}
              hint="上游尝试次数"
              icon={<Activity className="h-4 w-4" />}
            />
            <MetricCard
              label="模型失败"
              value={formatMetric(metrics?.model_failures ?? null)}
              hint="失败的上游尝试"
              tone={(metrics?.model_failures ?? 0) > 0 ? 'danger' : 'success'}
              icon={<AlertTriangle className="h-4 w-4" />}
            />
            <MetricCard
              label="输入 Token"
              value={formatMetric(metrics?.input_tokens ?? null)}
              hint="未知表示上游未提供"
              tone="info"
              icon={<ArrowDownToLine className="h-4 w-4" />}
            />
            <MetricCard
              label="输出 Token"
              value={formatMetric(metrics?.output_tokens ?? null)}
              hint="未知表示上游未提供"
              tone="info"
              icon={<ArrowUpFromLine className="h-4 w-4" />}
            />
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="按任务统计"
        description="按上游尝试统计，重试和回退分别计数。"
        actions={
          <div className="inline-flex h-9 flex-wrap items-center gap-1 rounded-md border border-border/60 bg-muted/40 p-0.5">
            {[
              { value: 24, label: '24 小时' },
              { value: 168, label: '7 天' },
            ].map((option) => (
              <Button
                key={option.value}
                type="button"
                size="sm"
                variant={hours === option.value ? 'default' : 'ghost'}
                className="h-full px-2.5 text-xs"
                onClick={() => setHours(option.value)}
              >
                {option.label}
              </Button>
            ))}
          </div>
        }
      >
        {usage.loading ? (
          <LoadingBlock label="正在加载调用明细…" rows={3} />
        ) : usage.error != null ? (
          <ErrorBlock
            title="模型调用明细加载失败"
            message={getApiErrorMessage(usage.error, '请确认统计服务可用后重试')}
            onRetry={usage.reload}
            retrying={usage.loading}
          />
        ) : tasks.length === 0 ? (
          <EmptyBlock title="暂无模型调用记录" description="所选时间范围内还没有模型调用。" />
        ) : (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <MetricCard
                label="调用次数"
                value={formatMetric(usage.data?.request_count ?? 0)}
                hint="所选时间段内"
                icon={<Activity className="h-4 w-4" />}
              />
              <MetricCard
                label="失败次数"
                value={formatMetric(failures)}
                hint="上游返回失败"
                tone={failures > 0 ? 'danger' : 'success'}
                icon={<AlertTriangle className="h-4 w-4" />}
              />
              <MetricCard
                label="任务类型"
                value={formatMetric(tasks.length)}
                hint="按任务分组"
              />
            </div>
            <div className="overflow-x-auto rounded-md border border-border/60">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>任务</TableHead>
                    <TableHead className="text-right">调用</TableHead>
                    <TableHead className="text-right">失败率</TableHead>
                    <TableHead className="text-right">平均耗时</TableHead>
                    <TableHead>模型</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {tasks.map((task) => (
                    <TableRow key={task.task_name}>
                      <TableCell className="whitespace-nowrap text-sm">
                        {taskLabel(task.task_name)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatMetric(task.request_count)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatPercent(task.failure_rate)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatDuration(task.avg_duration)}
                      </TableCell>
                      <TableCell className="max-w-[16rem] truncate text-xs text-muted-foreground">
                        {task.models
                          .map((model) => model.model_name || model.provider_name || '未知模型')
                          .join('、') || '未知'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}
      </SectionCard>
    </PinnedPage>
  )
}
