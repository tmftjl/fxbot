import { useEffect, useMemo, useState } from 'react'
import { Globe, RefreshCw, Settings2 } from 'lucide-react'
import { toast } from 'sonner'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  aiProviderApi,
  type ModelRoutingData,
  type ModelRoutingTask,
  type ProviderItem,
} from '@/lib/api/ai'
import { cn } from '@/lib/utils'

const NONE = '__none__'

const AUTO_CAPABILITIES = new Set(['stt', 'tts', 'embedding'])

function fallbackLabel(task: ModelRoutingTask, defaultProvider: string): string {
  if (task.provider_type === 'web') return '不启用联网工具'
  if (task.task === 'vision') return '不启用视觉'
  if (AUTO_CAPABILITIES.has(task.provider_type)) return '自动选择第一个可用 Provider'
  return `跟随默认${defaultProvider ? `（${defaultProvider}）` : '（未设置）'}`
}

function taskHint(task: ModelRoutingTask): string {
  if (task.provider_type === 'web') return '搜索与网页读取共用这个服务；留空不开放统一联网工具。'
  if (task.task === 'vision') {
    return '留空表示不启用视觉：图片理解与表情识别都不会调用模型，也不会回落到默认对话模型。'
  }
  if (task.provider_type === 'stt') return '留空时自动使用第一个语音识别 Provider，这里只决定由哪个 Provider 执行。'
  if (task.provider_type === 'tts') return '留空时自动使用第一个语音合成 Provider，这里只决定由哪个 Provider 执行。'
  if (task.provider_type === 'embedding') return '留空时自动使用第一个嵌入 Provider，这里只决定由哪个 Provider 执行。'
  return '未单独分配时沿用默认对话模型；这里只决定由哪个 Provider 执行该任务。'
}

interface RoutingPanelProps {
  routing: ModelRoutingData | null
  providers: ProviderItem[]
  loading: boolean
  error: string | null
  onRefresh: () => Promise<void> | void
  onAddWebService: () => void
  onEditWebService: (name: string) => void
}

export function RoutingPanel({
  routing,
  providers,
  loading,
  error,
  onRefresh,
  onAddWebService,
  onEditWebService,
}: RoutingPanelProps) {
  const [selectedTask, setSelectedTask] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [saving, setSaving] = useState(false)

  const visibleTasks = useMemo(
    () => (routing?.tasks ?? []).filter((item) => showAdvanced || !item.advanced),
    [routing, showAdvanced],
  )

  useEffect(() => {
    if (!visibleTasks.some((item) => item.task === selectedTask)) {
      setSelectedTask(visibleTasks[0]?.task ?? '')
    }
  }, [visibleTasks, selectedTask])

  const currentTask = visibleTasks.find((item) => item.task === selectedTask) ?? null
  const isWeb = currentTask?.provider_type === 'web'
  const isVision = currentTask?.task === 'vision'
  const isAuto = currentTask ? AUTO_CAPABILITIES.has(currentTask.provider_type) : false

  const isWebServiceTask = isWeb ?? false
  const availableProviders = useMemo(
    () =>
      (routing?.providers ?? []).filter(
        (item) => item.provider_type === (currentTask?.provider_type ?? 'chat'),
      ),
    [routing, currentTask],
  )
  const webServices = routing?.web_services ?? []

  const assignedName =
    currentTask?.provider ||
    (!isWeb && !isVision && !isAuto ? routing?.default_provider ?? '' : '')
  const assignedProvider = providers.find((item) => item.name === assignedName) ?? null
  const assignedWebService = webServices.find((item) => item.name === assignedName) ?? null

  const options = isWeb
    ? webServices.map((item) => ({ value: item.name, label: `${item.name} · ${item.adapter}` }))
    : availableProviders.map((item) => ({
        value: item.name,
        label: `${item.name} · ${item.model || item.type_label}`,
      }))

  const detailRows = isWeb
    ? [
        { label: '接口类型', value: assignedWebService?.adapter || '—' },
        { label: '超时', value: assignedWebService ? `${assignedWebService.timeout} 秒` : '—' },
        { label: '密钥', value: assignedWebService ? (assignedWebService.has_api_key ? '已配置' : '未配置') : '—' },
      ]
    : [
        { label: '实际模型', value: assignedProvider?.model || '—' },
        { label: '接口类型', value: assignedProvider?.type_label || '—' },
        { label: '超时', value: assignedProvider ? `${assignedProvider.timeout} 秒` : '—' },
        {
          label: '密钥',
          value: assignedProvider ? (assignedProvider.has_api_key ? '已配置' : '未配置') : '—',
        },
      ]

  const assign = async (value: string) => {
    if (!currentTask || saving) return
    setSaving(true)
    try {
      await aiProviderApi.setRouting(currentTask.task, value === NONE ? '' : value)
      toast.success(
        value === NONE
          ? isWeb
            ? '已关闭联网工具'
            : isVision
              ? '已关闭视觉识别'
              : '已改为跟随默认'
          : `已分配给「${value}」`,
      )
      await onRefresh()
    } catch (assignError) {
      toast.error(getApiErrorMessage(assignError, '保存任务分配失败'))
    } finally {
      setSaving(false)
    }
  }

  if (loading && !routing) return <LoadingBlock label="正在加载任务路由…" rows={4} />
  if (error && !routing) return <ErrorBlock message={error} onRetry={() => void onRefresh()} retrying={loading} />

  return (
    <div className="grid gap-4 lg:grid-cols-[220px_minmax(0,1fr)]">
      <Card className="h-fit">
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="text-sm">功能任务</CardTitle>
            <div className="flex items-center gap-1.5">
              <span className="text-2xs text-muted-foreground">高级</span>
              <Switch checked={showAdvanced} onCheckedChange={setShowAdvanced} />
            </div>
          </div>
        </CardHeader>
        <CardContent className="p-0 pb-2 sm:p-0 sm:pb-2">
          <div className="flex flex-col">
            {visibleTasks.length === 0 ? (
              <p className="px-4 py-6 text-center text-xs text-muted-foreground">暂无任务</p>
            ) : (
              visibleTasks.map((task) => (
                <button
                  key={task.task}
                  type="button"
                  className={cn(
                    'flex w-full flex-col items-start gap-0.5 px-4 py-2.5 text-left transition-colors',
                    selectedTask === task.task ? 'bg-primary/10 text-primary' : 'hover:bg-muted/40',
                  )}
                  onClick={() => setSelectedTask(task.task)}
                >
                  <span className="flex items-center gap-1.5 text-sm font-medium">
                    {task.label}
                    {task.advanced && <Badge variant="secondary" className="px-1 py-0 text-2xs">高级</Badge>}
                  </span>
                  <span className="w-full truncate text-2xs text-muted-foreground">
                    {task.provider ||
                      (task.provider_type === 'web'
                        ? '未启用'
                        : AUTO_CAPABILITIES.has(task.provider_type)
                          ? '自动选择'
                          : `跟随默认 · ${routing?.default_provider || '未设置'}`)}
                  </span>
                </button>
              ))
            )}
          </div>
          <div className="px-2 pt-1">
            <Button
              variant="ghost"
              size="sm"
              className="w-full justify-start gap-2 text-muted-foreground hover:text-foreground"
              onClick={() => void onRefresh()}
              disabled={loading}
            >
              <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
              刷新任务分配
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-4 sm:p-6">
          {error && <ErrorBlock message={error} onRetry={() => void onRefresh()} retrying={loading} />}
          {!currentTask ? (
            <EmptyBlock title="暂无功能任务" description="当前筛选下没有可分配的任务。" icon={<Settings2 className="h-8 w-8" />} />
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="text-base font-semibold">{currentTask.label}</h3>
                  <p className="mt-1 text-sm text-muted-foreground">{currentTask.description}</p>
                </div>
                <Badge variant={currentTask.provider ? 'default' : 'secondary'}>
                  {currentTask.provider
                    ? isWeb
                      ? '已启用'
                      : '单独分配'
                    : isWeb || isVision
                      ? '未启用'
                      : isAuto
                        ? '自动选择'
                        : '跟随默认'}
                </Badge>
              </div>

              <div className="space-y-2">
                <Label>{isWeb ? '搜索服务' : '分配模型'}</Label>
                <Select
                  value={currentTask.provider || NONE}
                  onValueChange={(value) => void assign(value)}
                  disabled={saving}
                >
                  <SelectTrigger className="max-w-md">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NONE}>{fallbackLabel(currentTask, routing?.default_provider ?? '')}</SelectItem>
                    {options.map((option) => (
                      <SelectItem key={option.value} value={option.value}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="text-xs leading-relaxed text-muted-foreground">{taskHint(currentTask)}</p>
              </div>

              {isWebServiceTask && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="outline" size="sm" onClick={onAddWebService}>
                    <Globe className="h-4 w-4" />
                    添加联网服务
                  </Button>
                  {currentTask.provider && (
                    <Button variant="ghost" size="sm" onClick={() => onEditWebService(currentTask.provider)}>
                      编辑「{currentTask.provider}」
                    </Button>
                  )}
                </div>
              )}

              <div className="grid gap-3 rounded-lg bg-muted/40 p-3 sm:grid-cols-2 lg:grid-cols-4">
                {detailRows.map((row) => (
                  <div key={row.label} className="flex min-w-0 flex-col gap-1">
                    <span className="text-2xs text-muted-foreground">{row.label}</span>
                    <span className="truncate text-sm font-medium">{row.value}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
