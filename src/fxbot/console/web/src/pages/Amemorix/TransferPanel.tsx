import { useEffect, useRef, useState } from 'react'
import { Download, Eye, RefreshCw, Upload } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatTime, readFileBase64 } from '@/components/memory/format'
import { JsonView } from '@/components/memory/json-view'
import { Alert, AlertDescription } from '@/components/ui/alert'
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
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  amemorixApi,
  type AmemorixBundle,
  type AmemorixExportResult,
  type AmemorixImportSettings,
  type AmemorixImportTask,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

type TransferTab = 'bundles' | 'imports'

const TASK_STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  preparing: '准备中',
  running: '运行中',
  cancel_requested: '取消中',
  cancelled: '已取消',
  completed: '已完成',
  failed: '失败',
}

function taskStatusVariant(status: string): 'default' | 'secondary' | 'destructive' | 'outline' {
  if (status === 'completed') return 'default'
  if (status === 'failed') return 'destructive'
  if (status === 'running' || status === 'preparing' || status === 'queued' || status === 'cancel_requested') {
    return 'secondary'
  }
  return 'outline'
}

export function TransferPanel({ tenant }: { tenant: string }) {
  const [tab, setTab] = useState<TransferTab>('bundles')

  const [bundles, setBundles] = useState<AmemorixBundle[]>([])
  const [bundleLoading, setBundleLoading] = useState(true)
  const [bundleError, setBundleError] = useState<string | null>(null)
  const [bundleGlobal, setBundleGlobal] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [exportResult, setExportResult] = useState<AmemorixExportResult | null>(null)
  const [inspectPath, setInspectPath] = useState('')
  const [inspectLoading, setInspectLoading] = useState(false)
  const [inspectResult, setInspectResult] = useState<Record<string, unknown> | null>(null)
  const [inspectError, setInspectError] = useState<string | null>(null)
  const [bundleImporting, setBundleImporting] = useState(false)
  const [uninstallTarget, setUninstallTarget] = useState<AmemorixBundle | null>(null)
  const [uninstalling, setUninstalling] = useState(false)
  const bundleFileRef = useRef<HTMLInputElement>(null)

  const [importTasks, setImportTasks] = useState<AmemorixImportTask[]>([])
  const [importSettings, setImportSettings] = useState<AmemorixImportSettings | null>(null)
  const [importsLoading, setImportsLoading] = useState(true)
  const [importsError, setImportsError] = useState<string | null>(null)
  const [pasteName, setPasteName] = useState('')
  const [pasteText, setPasteText] = useState('')
  const [llmEnabled, setLlmEnabled] = useState(true)
  const [pasting, setPasting] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [taskDetail, setTaskDetail] = useState<AmemorixImportTask | null>(null)
  const [taskDetailLoading, setTaskDetailLoading] = useState(false)
  const [taskBusy, setTaskBusy] = useState('')
  const [cancelTarget, setCancelTarget] = useState<AmemorixImportTask | null>(null)
  const importFileRef = useRef<HTMLInputElement>(null)

  const loadBundles = async () => {
    setBundleLoading(true)
    setBundleError(null)
    try {
      const result = await amemorixApi.bundles()
      setBundles(result.items)
    } catch (loadError) {
      setBundleError(getApiErrorMessage(loadError, '加载记忆包失败'))
    } finally {
      setBundleLoading(false)
    }
  }

  const loadImports = async () => {
    setImportsLoading(true)
    setImportsError(null)
    try {
      const [list, settings] = await Promise.all([
        amemorixApi.imports(),
        amemorixApi.importSettings(),
      ])
      setImportTasks(list.items)
      setImportSettings(settings.settings ?? list.settings ?? null)
    } catch (loadError) {
      setImportsError(getApiErrorMessage(loadError, '加载导入任务失败'))
    } finally {
      setImportsLoading(false)
    }
  }

  useEffect(() => {
    void loadBundles()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    void loadImports()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const exportBundle = async (global: boolean) => {
    if (!global && !tenant) {
      toast.warning('请先选择会话')
      return
    }
    setExporting(true)
    setInspectError(null)
    try {
      const result = await amemorixApi.exportBundle(global ? '' : tenant)
      if (!result.file_name) {
        toast.warning('没有可导出的记忆')
        return
      }
      setExportResult(result)
      if (result.path) setInspectPath(result.path)
      toast.success(`已导出 ${result.file_name}`)
    } catch (exportError) {
      toast.error(getApiErrorMessage(exportError, '导出记忆包失败'))
    } finally {
      setExporting(false)
    }
  }

  const inspectBundle = async () => {
    if (!inspectPath.trim()) {
      setInspectError('请填写服务端记忆包路径')
      return
    }
    setInspectLoading(true)
    setInspectError(null)
    setInspectResult(null)
    try {
      setInspectResult(await amemorixApi.inspectBundle(inspectPath.trim()))
    } catch (loadError) {
      setInspectError(getApiErrorMessage(loadError, '检查记忆包失败'))
    } finally {
      setInspectLoading(false)
    }
  }

  const importBundle = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!bundleGlobal && !tenant) {
      toast.warning('请先选择会话，或开启全局安装')
      return
    }
    setBundleImporting(true)
    try {
      const contentBase64 = await readFileBase64(file)
      await amemorixApi.importBundle({
        file_name: file.name,
        content_base64: contentBase64,
        tenant: bundleGlobal ? '' : tenant,
      })
      toast.success('记忆包已安装')
      await loadBundles()
    } catch (importError) {
      toast.error(getApiErrorMessage(importError, '安装记忆包失败'))
    } finally {
      setBundleImporting(false)
    }
  }

  const uninstall = async () => {
    if (!uninstallTarget) return
    setUninstalling(true)
    try {
      await amemorixApi.uninstallBundle(uninstallTarget.installation_id)
      toast.success('记忆包已卸载')
      setUninstallTarget(null)
      await loadBundles()
    } catch (uninstallError) {
      toast.error(getApiErrorMessage(uninstallError, '卸载记忆包失败'))
    } finally {
      setUninstalling(false)
    }
  }

  const submitPaste = async () => {
    if (!tenant) {
      toast.warning('请先选择会话')
      return
    }
    if (!pasteText.trim()) {
      toast.warning('导入内容不能为空')
      return
    }
    setPasting(true)
    try {
      await amemorixApi.pasteImport({
        tenant,
        name: pasteName.trim() || 'paste.txt',
        content: pasteText,
        llm_enabled: llmEnabled,
      })
      setPasteText('')
      setPasteName('')
      toast.success('已创建导入任务')
      await loadImports()
    } catch (pasteError) {
      toast.error(getApiErrorMessage(pasteError, '创建导入任务失败'))
    } finally {
      setPasting(false)
    }
  }

  const uploadImport = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!tenant) {
      toast.warning('请先选择会话')
      return
    }
    const maxMb = Number(importSettings?.max_file_size_mb ?? 0)
    if (maxMb > 0 && file.size > maxMb * 1024 * 1024) {
      toast.error(`文件不能超过 ${maxMb} MB`)
      return
    }
    if (!/\.(txt|md|json)$/i.test(file.name)) {
      toast.error('只支持 txt、md、json 文件')
      return
    }
    setUploading(true)
    try {
      const contentBase64 = await readFileBase64(file)
      await amemorixApi.uploadImport({
        tenant,
        file_name: file.name,
        content_base64: contentBase64,
        llm_enabled: llmEnabled,
      })
      toast.success('已创建导入任务')
      await loadImports()
    } catch (uploadError) {
      toast.error(getApiErrorMessage(uploadError, '上传导入失败'))
    } finally {
      setUploading(false)
    }
  }

  const openTaskDetail = async (task: AmemorixImportTask) => {
    setTaskDetail(task)
    setTaskDetailLoading(true)
    try {
      const result = await amemorixApi.importTask(task.task_id)
      setTaskDetail(result.task ?? task)
    } catch (detailError) {
      toast.error(getApiErrorMessage(detailError, '加载导入任务详情失败'))
    } finally {
      setTaskDetailLoading(false)
    }
  }

  const cancelImport = async () => {
    if (!cancelTarget) return
    setTaskBusy(cancelTarget.task_id)
    try {
      await amemorixApi.cancelImport(cancelTarget.task_id)
      toast.success('已请求取消')
      setCancelTarget(null)
      await loadImports()
    } catch (cancelError) {
      toast.error(getApiErrorMessage(cancelError, '取消失败'))
    } finally {
      setTaskBusy('')
    }
  }

  const retryImport = async (task: AmemorixImportTask) => {
    setTaskBusy(task.task_id)
    try {
      await amemorixApi.retryImport(task.task_id)
      toast.success('已提交重试')
      await loadImports()
      if (taskDetail?.task_id === task.task_id) await openTaskDetail(task)
    } catch (retryError) {
      toast.error(getApiErrorMessage(retryError, '重试失败'))
    } finally {
      setTaskBusy('')
    }
  }

  return (
    <div className="space-y-3">
      <TabButtonGroup
        value={tab}
        onValueChange={(value) => setTab(value as TransferTab)}
        className="w-full sm:w-auto"
        options={[
          { value: 'bundles', label: '记忆包' },
          { value: 'imports', label: '导入任务' },
        ]}
      />

      {tab === 'bundles' && (
        <div className="space-y-3">
          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
              <CardTitle className="text-base">记忆包</CardTitle>
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Switch checked={bundleGlobal} onCheckedChange={setBundleGlobal} />
                  全局安装
                </label>
                <Button variant="outline" size="sm" onClick={() => void loadBundles()} disabled={bundleLoading}>
                  <RefreshCw className={cn('h-4 w-4', bundleLoading && 'animate-spin')} />
                  刷新
                </Button>
                <Button variant="outline" size="sm" onClick={() => void exportBundle(false)} disabled={exporting || !tenant}>
                  <Download className="h-4 w-4" />
                  导出当前会话
                </Button>
                <Button variant="outline" size="sm" onClick={() => void exportBundle(true)} disabled={exporting}>
                  <Download className="h-4 w-4" />
                  导出全部
                </Button>
                <Button size="sm" onClick={() => bundleFileRef.current?.click()} disabled={bundleImporting}>
                  <Upload className="h-4 w-4" />
                  {bundleImporting ? '安装中…' : '安装记忆包'}
                </Button>
                <input
                  ref={bundleFileRef}
                  type="file"
                  accept=".amembundle,.zip"
                  className="hidden"
                  onChange={(event) => void importBundle(event)}
                />
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {bundleError && <ErrorBlock message={bundleError} onRetry={() => void loadBundles()} retrying={bundleLoading} />}

              {exportResult && (
                <Alert>
                  <AlertDescription className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span>已生成</span>
                      {exportResult.file_name && (
                        <a
                          className="font-medium text-primary underline-offset-4 hover:underline"
                          href={amemorixApi.bundleFileUrl(exportResult.file_name)}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {exportResult.file_name}
                        </a>
                      )}
                      {exportResult.size !== undefined && (
                        <span className="text-muted-foreground">{exportResult.size} bytes</span>
                      )}
                    </div>
                    {exportResult.path && (
                      <div className="break-all font-mono text-2xs text-muted-foreground">
                        服务端路径：{exportResult.path}
                      </div>
                    )}
                    <details>
                      <summary className="cursor-pointer text-xs font-medium">导出清单</summary>
                      <div className="mt-2">
                        <JsonView value={exportResult} maxHeight="14rem" />
                      </div>
                    </details>
                  </AlertDescription>
                </Alert>
              )}

              <div className="space-y-1.5 rounded-lg border p-3">
                <Label htmlFor="bundle-inspect-path" className="text-xs">
                  检查服务端记忆包
                </Label>
                <div className="flex flex-wrap gap-2">
                  <Input
                    id="bundle-inspect-path"
                    value={inspectPath}
                    placeholder="填写服务端记忆包路径，例如导出结果中的路径"
                    className="min-w-[200px] flex-1"
                    onChange={(event) => setInspectPath(event.target.value)}
                  />
                  <Button variant="outline" onClick={() => void inspectBundle()} disabled={inspectLoading}>
                    <Eye className="h-4 w-4" />
                    {inspectLoading ? '检查中…' : '检查'}
                  </Button>
                </div>
                <p className="text-2xs text-muted-foreground">
                  仅支持服务端已有文件路径；导出后会自动填入返回路径，不接受任意本地路径。
                </p>
                {inspectError && <p className="text-xs text-destructive">{inspectError}</p>}
                {inspectResult && <JsonView value={inspectResult} maxHeight="18rem" />}
              </div>

              {bundleLoading && bundles.length === 0 ? (
                <LoadingBlock label="正在加载记忆包…" rows={3} />
              ) : bundles.length === 0 ? (
                <EmptyBlock title="没有已安装的记忆包" description="安装 .amembundle 或导入任务完成后会出现在这里。" />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="min-w-[220px]">名称</TableHead>
                      <TableHead>版本</TableHead>
                      <TableHead>范围</TableHead>
                      <TableHead>段落</TableHead>
                      <TableHead>状态</TableHead>
                      <TableHead>更新时间</TableHead>
                      <TableHead className="text-right">操作</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {bundles.map((row) => (
                      <TableRow key={row.installation_id}>
                        <TableCell>
                          <div className="font-medium">{row.name || row.package_id}</div>
                          <div className="line-clamp-2 text-xs text-muted-foreground">
                            {row.description || row.package_id}
                          </div>
                        </TableCell>
                        <TableCell>{row.version || '—'}</TableCell>
                        <TableCell>
                          {row.scope_type === 'global' ? '全局' : row.chat_id || '会话'}
                        </TableCell>
                        <TableCell className="tabular-nums">{row.paragraph_count}</TableCell>
                        <TableCell>
                          <Badge variant="outline">{row.status || '—'}</Badge>
                        </TableCell>
                        <TableCell className="text-xs">{formatTime(row.updated_at || row.installed_at)}</TableCell>
                        <TableCell>
                          <div className="flex justify-end">
                            <Button
                              variant="ghost"
                              size="sm"
                              className="text-destructive hover:text-destructive"
                              onClick={() => setUninstallTarget(row)}
                            >
                              卸载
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
        </div>
      )}

      {tab === 'imports' && (
        <div className="space-y-3">
          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
              <CardTitle className="text-base">导入文本</CardTitle>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="outline" size="sm" onClick={() => void loadImports()} disabled={importsLoading}>
                  <RefreshCw className={cn('h-4 w-4', importsLoading && 'animate-spin')} />
                  刷新
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => importFileRef.current?.click()}
                  disabled={uploading || !tenant}
                >
                  <Upload className="h-4 w-4" />
                  {uploading ? '上传中…' : '上传文件'}
                </Button>
                <input
                  ref={importFileRef}
                  type="file"
                  accept=".txt,.md,.json"
                  className="hidden"
                  onChange={(event) => void uploadImport(event)}
                />
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="text-xs text-muted-foreground">
                单任务最多 {importSettings?.max_files_per_task ?? '—'} 个文件，单文件{' '}
                {importSettings?.max_file_size_mb ?? '—'} MB；粘贴上限 {importSettings?.max_paste_chars ?? '—'} 字。
              </div>
              {importsError && <ErrorBlock message={importsError} onRetry={() => void loadImports()} retrying={importsLoading} />}
              <div className="flex flex-wrap items-center gap-3">
                <Input
                  value={pasteName}
                  placeholder="文件名，如 chat.txt"
                  className="max-w-xs"
                  onChange={(event) => setPasteName(event.target.value)}
                />
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Switch checked={llmEnabled} onCheckedChange={setLlmEnabled} />
                  启用 LLM 抽取
                </label>
              </div>
              <Textarea
                value={pasteText}
                rows={7}
                placeholder="粘贴要导入的文本"
                onChange={(event) => setPasteText(event.target.value)}
              />
              <div className="flex justify-end">
                <Button onClick={() => void submitPaste()} disabled={pasting || !tenant || !pasteText.trim()}>
                  {pasting ? '创建中…' : '创建粘贴导入'}
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">导入任务</CardTitle>
              <p className="text-xs text-muted-foreground">任务状态来自 /amemorix/imports；详情按任务实时读取。</p>
            </CardHeader>
            <CardContent>
              {importsLoading && importTasks.length === 0 ? (
                <LoadingBlock label="正在加载导入任务…" rows={3} />
              ) : importTasks.length === 0 ? (
                <EmptyBlock title="没有导入任务" description="粘贴文本或上传 txt/md/json 后会创建导入任务。" />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="min-w-[220px]">任务</TableHead>
                      <TableHead>状态</TableHead>
                      <TableHead className="min-w-[180px]">步骤</TableHead>
                      <TableHead className="text-right">操作</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {importTasks.map((row) => (
                      <TableRow key={row.task_id}>
                        <TableCell>
                          <div className="break-all font-mono text-xs">{row.task_id}</div>
                          <div className="text-xs text-muted-foreground">{row.source || '—'}</div>
                        </TableCell>
                        <TableCell>
                          <Badge variant={taskStatusVariant(row.status)}>
                            {TASK_STATUS_LABELS[row.status] ?? row.status}
                          </Badge>
                        </TableCell>
                        <TableCell className="max-w-[260px] truncate text-xs" title={row.current_step}>
                          {row.current_step || '—'}
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-wrap justify-end gap-1">
                            <Button variant="ghost" size="sm" onClick={() => void openTaskDetail(row)}>
                              <Eye className="h-3.5 w-3.5" />
                              详情
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              disabled={taskBusy === row.task_id}
                              onClick={() => void retryImport(row)}
                            >
                              重试
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              className="text-destructive hover:text-destructive"
                              disabled={taskBusy === row.task_id}
                              onClick={() => setCancelTarget(row)}
                            >
                              取消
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
        </div>
      )}

      <Dialog
        open={Boolean(taskDetail)}
        onOpenChange={(next) => {
          if (!next) setTaskDetail(null)
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>导入任务详情</DialogTitle>
            <DialogDescription className="break-all">{taskDetail?.task_id ?? ''}</DialogDescription>
          </DialogHeader>
          {taskDetailLoading ? (
            <LoadingBlock label="正在加载任务详情…" rows={3} />
          ) : (
            <JsonView value={taskDetail} maxHeight="60vh" />
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setTaskDetail(null)}>
              关闭
            </Button>
            <Button
              variant="outline"
              onClick={() => taskDetail && void openTaskDetail(taskDetail)}
              disabled={taskDetailLoading}
            >
              <RefreshCw className={cn('h-4 w-4', taskDetailLoading && 'animate-spin')} />
              刷新状态
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(uninstallTarget)}
        onOpenChange={(next) => {
          if (!next) setUninstallTarget(null)
        }}
        title="卸载记忆包"
        description={`确认卸载「${uninstallTarget?.name || uninstallTarget?.package_id || ''}」？已导入的记忆是否回退以服务端结果为准。`}
        confirmLabel="卸载"
        destructive
        loading={uninstalling}
        onConfirm={() => void uninstall()}
      />

      <ConfirmDialog
        open={Boolean(cancelTarget)}
        onOpenChange={(next) => {
          if (!next) setCancelTarget(null)
        }}
        title="取消导入任务"
        description={`确认请求取消导入任务「${cancelTarget?.task_id ?? ''}」？已写入的数据不会被自动回滚。`}
        confirmLabel="取消任务"
        destructive
        loading={Boolean(cancelTarget && taskBusy === cancelTarget.task_id)}
        onConfirm={() => void cancelImport()}
      />
    </div>
  )
}
