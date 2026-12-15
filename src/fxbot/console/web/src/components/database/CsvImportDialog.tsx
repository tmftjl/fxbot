import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Loader2, ShieldAlert, Upload } from 'lucide-react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { databaseApi } from '@/lib/api/database'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import type { CsvPreview, DatabaseSchema, DatabaseWriteResult } from '@/lib/types/contracts'
import { formatEpochSeconds, newRequestId } from './helpers'

const MAX_CSV_BYTES = 10 * 1024 * 1024

interface CsvImportDialogProps {
  open: boolean
  dbId: string
  table: string
  schema: DatabaseSchema
  onOpenChange: (open: boolean) => void
  onCompleted: (result: DatabaseWriteResult) => void
  onUnknownOutcome: (taskId: string) => void
}

/** CSV 两步导入：先预览逐行错误，再以不可变快照提交；前端不提供隐式 upsert。 */
export function CsvImportDialog({
  open,
  dbId,
  table,
  schema,
  onOpenChange,
  onCompleted,
  onUnknownOutcome,
}: CsvImportDialogProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<CsvPreview | null>(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [commitBusy, setCommitBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [requestId, setRequestId] = useState('')
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!open) return
    setFile(null)
    setPreview(null)
    setPreviewBusy(false)
    setCommitBusy(false)
    setError(null)
    setRequestId('')
    setNow(Date.now())
    if (inputRef.current) inputRef.current.value = ''
  }, [open, dbId, table])

  useEffect(() => {
    if (!preview) return
    const timer = window.setInterval(() => setNow(Date.now()), 15000)
    return () => window.clearInterval(timer)
  }, [preview])

  const busy = previewBusy || commitBusy
  const expired = preview ? preview.expires_at * 1000 <= now : false
  const previewErrors = preview?.errors ?? []
  const canCommit =
    !!preview && previewErrors.length === 0 && !expired && !busy && !!requestId

  const selectFile = (next: File | null) => {
    setError(null)
    setPreview(null)
    setRequestId('')
    if (next && next.size > MAX_CSV_BYTES) {
      setFile(null)
      setError('CSV 文件不能超过 10 MB')
      if (inputRef.current) inputRef.current.value = ''
      return
    }
    setFile(next)
  }

  const runPreview = async () => {
    if (!file || busy) return
    setPreviewBusy(true)
    setError(null)
    try {
      const result = await databaseApi.previewCsv(dbId, table, file)
      setPreview(result)
      setRequestId(newRequestId())
      setNow(Date.now())
    } catch (previewError) {
      setError(getApiErrorMessage(previewError, 'CSV 预检失败'))
    } finally {
      setPreviewBusy(false)
    }
  }

  const commit = async () => {
    if (!preview || !canCommit) return
    setCommitBusy(true)
    setError(null)
    const taskRequestId = requestId || newRequestId()
    setRequestId(taskRequestId)
    try {
      const result = await databaseApi.commitCsv(dbId, table, preview.preview_id, taskRequestId)
      onCompleted(result)
      onOpenChange(false)
    } catch (commitError) {
      const message = getApiErrorMessage(commitError, 'CSV 提交失败')
      setError(message)
      if (commitError instanceof ApiError) {
        const previewGone =
          commitError.status === 404 || /预检.*(不存在|过期)|过期.*预检/.test(message)
        if (previewGone) {
          setPreview(null)
          setRequestId('')
        } else if (!/仍在处理中/.test(message)) {
          setRequestId(newRequestId())
        }
      } else {
        onUnknownOutcome(taskRequestId)
      }
    } finally {
      setCommitBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!busy) onOpenChange(next)
      }}
    >
      <DialogContent className="max-h-[90vh] max-w-3xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>导入 CSV · <span className="font-mono">{table}</span></DialogTitle>
          <DialogDescription>
            先预检，再提交。预检快照有效期 10 分钟且绑定当前用户、库和表；提交为整批事务，任一行失败整批回滚。
          </DialogDescription>
        </DialogHeader>

        <Alert>
          <ShieldAlert className="h-4 w-4" />
          <AlertTitle>格式与安全说明</AlertTitle>
          <AlertDescription className="space-y-1">
            <p>仅支持 UTF-8 CSV，上限 10 MB / 10000 行；第一版只新增，不默认覆盖现有主键。</p>
            <p>
              导出时，以 <code>=</code>、<code>+</code>、<code>-</code>、<code>@</code>、制表符或回车开头的单元格会前置
              单引号，用于防电子表格公式注入；导入不会自动去掉这些转义，请在源文件中自行处理。
            </p>
            <p>敏感列不会出现在可导入列中；表头与字段权限以当前表结构为准。</p>
            <p className="text-xs text-muted-foreground">
              可导入列：
              {schema.columns
                .filter((column) => column.writable && !column.generated && !column.sensitive)
                .map((column) => column.name)
                .join('、') || '无'}
            </p>
          </AlertDescription>
        </Alert>

        {error && (
          <Alert variant="destructive">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>操作失败</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="flex flex-col gap-2 rounded-md border p-3 sm:flex-row sm:items-center">
          <FileSpreadsheet className="h-5 w-5 shrink-0 text-muted-foreground" />
          <Input
            ref={inputRef}
            type="file"
            accept=".csv,text/csv"
            disabled={busy}
            className="h-9 cursor-pointer text-xs file:mr-3 file:rounded file:border-0 file:bg-muted file:px-2 file:py-1 file:text-xs"
            onChange={(event) => selectFile(event.target.files?.[0] ?? null)}
          />
          <Button variant="outline" size="sm" disabled={!file || busy} onClick={() => void runPreview()}>
            {previewBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
            {preview ? '重新预检' : '预检文件'}
          </Button>
        </div>

        {preview && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Badge variant={previewErrors.length === 0 && !expired ? 'default' : 'destructive'}>
                {previewErrors.length === 0 ? '预检通过' : `${previewErrors.length} 个错误`}
              </Badge>
              <span className="text-muted-foreground">
                解析到 {preview.row_count} 行数据 · 有效至 {formatEpochSeconds(preview.expires_at)}
              </span>
              {expired && <Badge variant="destructive">预检已过期</Badge>}
            </div>

            {previewErrors.length === 0 ? (
              <Alert>
                <CheckCircle2 className="h-4 w-4" />
                <AlertTitle>可以提交</AlertTitle>
                <AlertDescription>
                  提交前后端会重新校验权限、字段与冲突；提交后生成写任务与写前备份。
                </AlertDescription>
              </Alert>
            ) : (
              <div className="space-y-2">
                <Alert variant="warning">
                  <AlertTriangle className="h-4 w-4" />
                  <AlertTitle>存在错误，禁止提交</AlertTitle>
                  <AlertDescription>修正源文件后重新预检；当前快照不会写入数据库。</AlertDescription>
                </Alert>
                <div className="max-h-56 overflow-auto rounded-md border">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-muted/40">
                        <TableHead className="w-16">行</TableHead>
                        <TableHead className="w-32">字段</TableHead>
                        <TableHead>原因</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {previewErrors.map((item, index) => (
                        <TableRow key={`${item.row}-${item.field ?? 'row'}-${index}`}>
                          <TableCell className="font-mono text-xs">{item.row}</TableCell>
                          <TableCell className="font-mono text-xs">{item.field ?? '-'}</TableCell>
                          <TableCell className="text-xs">{item.message}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </div>
            )}
            <p className="font-mono text-2xs text-muted-foreground">preview_id: {preview.preview_id}</p>
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <Button disabled={!canCommit} onClick={() => void commit()}>
            {commitBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
            {commitBusy ? '提交中…' : '确认导入'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
