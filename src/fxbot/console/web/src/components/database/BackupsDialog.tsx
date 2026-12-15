import { useCallback, useEffect, useState } from 'react'
import { DatabaseBackup as BackupIcon, Loader2, RefreshCw, Save } from 'lucide-react'
import { toast } from 'sonner'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { databaseApi, type DatabaseBackup } from '@/lib/api/database'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import { formatEpochSeconds, newRequestId } from './helpers'

interface BackupsDialogProps {
  open: boolean
  dbId: string
  dbLabel: string
  onOpenChange: (open: boolean) => void
  onTask: (taskId: string) => void
}

/** 备份只展示 ID 与时间；恢复不在运行中的数据库页执行。 */
export function BackupsDialog({ open, dbId, dbLabel, onOpenChange, onTask }: BackupsDialogProps) {
  const [items, setItems] = useState<DatabaseBackup[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    if (!dbId) return
    setLoading(true)
    setError(null)
    try {
      const result = await databaseApi.listBackups(dbId)
      setItems(result.items)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '读取备份列表失败'))
    } finally {
      setLoading(false)
    }
  }, [dbId])

  useEffect(() => {
    if (!open) return
    setItems([])
    void load()
  }, [open, load])

  const createBackup = async () => {
    if (!dbId || busy) return
    const requestId = newRequestId()
    setBusy(true)
    try {
      const result = await databaseApi.createBackup(dbId, requestId)
      toast.success(`备份已创建：${result.backup_id}`)
      onTask(requestId)
      await load()
    } catch (backupError) {
      const message = getApiErrorMessage(backupError, '创建备份失败')
      toast.error(message)
      // 后端对明确失败已登记任务；没有响应时用 request_id 核对是否已落库。
      if (!(backupError instanceof ApiError)) onTask(requestId)
    } finally {
      setBusy(false)
    }
  }

  let content
  if (loading && items.length === 0) {
    content = <LoadingBlock label="正在读取备份列表…" rows={3} />
  } else if (error && items.length === 0) {
    content = <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />
  } else if (items.length === 0) {
    content = (
      <EmptyBlock
        title="还没有备份"
        description="手工备份与写前自动备份都会出现在这里。备份仅用于维护模式手工回滚。"
        icon={<BackupIcon className="h-8 w-8" />}
      />
    )
  } else {
    content = (
      <div className="space-y-2">
        {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
        <div className="max-h-72 overflow-auto rounded-md border">
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40">
                <TableHead className="w-12">#</TableHead>
                <TableHead>备份 ID</TableHead>
                <TableHead className="w-48">创建时间</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item, index) => (
                <TableRow key={item.id}>
                  <TableCell className="text-xs text-muted-foreground">{index + 1}</TableCell>
                  <TableCell className="font-mono text-xs">{item.id}</TableCell>
                  <TableCell className="text-xs">{formatEpochSeconds(item.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </div>
    )
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!busy) onOpenChange(next)
      }}
    >
      <DialogContent className="max-h-[85vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            备份列表
            <Badge variant="outline">{dbLabel || dbId}</Badge>
          </DialogTitle>
          <DialogDescription>
            写前自动备份与手工备份最多保留最近 20 份。运行中不提供一键恢复；需要停服务后由维护流程手工回滚。
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" disabled={loading} onClick={() => void load()}>
            <RefreshCw className={loading ? 'h-3.5 w-3.5 animate-spin' : 'h-3.5 w-3.5'} />
            刷新列表
          </Button>
          <Button size="sm" disabled={busy || !dbId} onClick={() => void createBackup()}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            {busy ? '备份中…' : '立即备份'}
          </Button>
        </div>

        {content}

        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>
            关闭
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
