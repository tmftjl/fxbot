import { AlertCircle, CheckCircle2, Loader2, X, XCircle } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import type { DatabaseTask } from '@/lib/types/contracts'

interface TaskStatusCardProps {
  task: DatabaseTask | null
  lookupError: string | null
  onDismiss: () => void
}

function statusView(task: DatabaseTask | null) {
  if (!task) {
    return { label: '核对中', variant: 'outline' as const, icon: <Loader2 className="h-4 w-4 animate-spin" /> }
  }
  if (task.status === 'running') {
    return { label: '执行中', variant: 'secondary' as const, icon: <Loader2 className="h-4 w-4 animate-spin" /> }
  }
  if (task.status === 'succeeded') {
    return { label: '已完成', variant: 'default' as const, icon: <CheckCircle2 className="h-4 w-4" /> }
  }
  return { label: '失败', variant: 'destructive' as const, icon: <XCircle className="h-4 w-4" /> }
}

/** 写任务结果：task_id 与 request_id 相同，页面轮询后端状态而不是重投写请求。 */
export function TaskStatusCard({ task, lookupError, onDismiss }: TaskStatusCardProps) {
  const view = statusView(task)
  const result = task?.result ?? null

  return (
    <Card className="border-dashed">
      <CardHeader className="flex-row items-start justify-between gap-2 space-y-0 py-3">
        <CardTitle className="flex min-w-0 flex-wrap items-center gap-2 text-sm font-medium">
          {view.icon}
          <span>写任务状态</span>
          <Badge variant={view.variant}>{view.label}</Badge>
          {task && (
            <span className="truncate font-mono text-xs font-normal text-muted-foreground">
              {task.id}
            </span>
          )}
        </CardTitle>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="h-7 w-7 shrink-0"
          aria-label="关闭写任务状态"
          onClick={onDismiss}
        >
          <X className="h-3.5 w-3.5" />
        </Button>
      </CardHeader>
      <CardContent className="space-y-2 pb-3 pt-0 text-xs">
        {lookupError && (
          <p className="flex items-start gap-1.5 text-amber-600 dark:text-amber-400">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {lookupError}
          </p>
        )}
        {task?.error && <p className="text-destructive">{task.error}</p>}
        {result && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-muted-foreground">
            <span>影响行数：{result.affected}</span>
            <span className="inline-flex items-center gap-1">
              备份 ID：
              <span className="font-mono text-foreground">{result.backup_id || '-'}</span>
            </span>
            {result.row?.pk && (
              <span className="inline-flex items-center gap-1">
                行主键：
                <span className="max-w-[240px] truncate font-mono text-foreground">
                  {result.row.pk}
                </span>
              </span>
            )}
          </div>
        )}
        {result && result.warnings.length > 0 && (
          <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-2 py-1.5 text-amber-700 dark:text-amber-300">
            <p className="mb-0.5 font-medium">后端提示</p>
            <ul className="list-inside list-disc space-y-0.5">
              {result.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        )}
        {task?.status === 'running' && (
          <p className="text-muted-foreground">正在轮询任务状态，写入结果以任务为准，请勿重复提交。</p>
        )}
      </CardContent>
    </Card>
  )
}
