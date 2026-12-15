import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, KeyRound, Loader2, Lock, Save, Sparkles } from 'lucide-react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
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
import { Textarea } from '@/components/ui/textarea'
import { databaseApi } from '@/lib/api/database'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import type {
  DatabaseColumn,
  DatabaseRow,
  DatabaseRows,
  DatabaseSchema,
  DatabaseWriteResult,
  DbValue,
} from '@/lib/types/contracts'
import { columnAffinity, formatCellValue, isLongTextField, newRequestId } from './helpers'

interface RowEditorDialogProps {
  open: boolean
  mode: 'create' | 'edit'
  dbId: string
  table: string
  schema: DatabaseSchema
  row: DatabaseRow | null
  onOpenChange: (open: boolean) => void
  onCompleted: (result: DatabaseWriteResult) => void
  onUnknownOutcome: (taskId: string) => void
  onRefreshRows: () => Promise<DatabaseRows | null>
}

interface FieldState {
  text: string
  bool: boolean
  isNull: boolean
  touched: boolean
}

function initialFieldState(column: DatabaseColumn, row: DatabaseRow | null, mode: 'create' | 'edit'): FieldState {
  const value = row?.values[column.name]
  return {
    text: value === null || value === undefined ? '' : formatCellValue(value),
    bool: value === true || value === 1 || value === '1' || value === 'true',
    isNull: mode === 'edit' && (value === null || value === undefined),
    touched: false,
  }
}

function fieldHint(column: DatabaseColumn, mode: 'create' | 'edit', affinity: string): string {
  const parts = [column.type || 'ANY']
  if (!column.nullable) parts.push('NOT NULL')
  if (mode === 'create') parts.push('留空不提交')
  if (affinity === 'BLOB') parts.push('二进制不可编辑')
  return parts.join(' · ')
}

/** 行新增/编辑：只提交显式修改字段，携带后端 version，敏感列不可编辑。 */
export function RowEditorDialog({
  open,
  mode,
  dbId,
  table,
  schema,
  row,
  onOpenChange,
  onCompleted,
  onUnknownOutcome,
  onRefreshRows,
}: RowEditorDialogProps) {
  const editableColumns = useMemo(() => {
    const primary = new Set(schema.primary_key)
    return schema.columns.filter(
      (column) =>
        column.writable &&
        !column.generated &&
        !column.sensitive &&
        columnAffinity(column.type) !== 'BLOB' &&
        (mode === 'create' || !primary.has(column.name)),
    )
  }, [schema, mode])

  // botops_targets.pinned 在后端按布尔语义校验，但列声明是 INTEGER。
  const isBooleanField = (column: DatabaseColumn) =>
    columnAffinity(column.type) === 'BOOLEAN' ||
    (schema.name === 'botops_targets' && column.name === 'pinned')

  const [draft, setDraft] = useState<Record<string, FieldState>>({})
  const [baseVersion, setBaseVersion] = useState('')
  const [requestId, setRequestId] = useState('')
  const [busy, setBusy] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [conflict, setConflict] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    const next: Record<string, FieldState> = {}
    for (const column of editableColumns) {
      next[column.name] = initialFieldState(column, row, mode)
    }
    setDraft(next)
    setBaseVersion(row?.version ?? '')
    setRequestId(newRequestId())
    setBusy(false)
    setSubmitError(null)
    setConflict(null)
  }, [open, editableColumns, row, mode])

  const sensitiveColumns = schema.columns.filter((column) => column.sensitive)
  const generatedColumns = schema.columns.filter((column) => column.generated)
  const pkColumns = schema.columns.filter((column) => schema.primary_key.includes(column.name))

  const updateField = (name: string, patch: Partial<FieldState>) => {
    setDraft((current) => ({
      ...current,
      [name]: { ...(current[name] ?? { text: '', bool: false, isNull: false, touched: false }), ...patch },
    }))
    setSubmitError(null)
    setConflict(null)
  }

  const buildValues = (): { values: Record<string, DbValue>; errors: string[] } => {
    const values: Record<string, DbValue> = {}
    const errors: string[] = []
    for (const column of editableColumns) {
      const state = draft[column.name]
      if (!state || !state.touched) continue
      const affinity = columnAffinity(column.type)
      if (state.isNull) {
        values[column.name] = null
        continue
      }
      if (isBooleanField(column)) {
        values[column.name] = state.bool
        continue
      }
      const text = state.text
      if (affinity === 'INTEGER') {
        const trimmed = text.trim()
        if (!/^[+-]?\d+$/.test(trimmed)) {
          errors.push(`${column.name} 需要整数`)
          continue
        }
        const parsed = Number(trimmed)
        if (!Number.isSafeInteger(parsed)) {
          errors.push(`${column.name} 超出安全整数范围`)
          continue
        }
        values[column.name] = parsed
        continue
      }
      if (affinity === 'REAL') {
        const parsed = Number(text.trim())
        if (!Number.isFinite(parsed)) {
          errors.push(`${column.name} 需要有限数值`)
          continue
        }
        values[column.name] = parsed
        continue
      }
      if (affinity === 'DATETIME' && text.trim() === '') {
        errors.push(`${column.name} 需要 ISO 8601 时间字符串`)
        continue
      }
      values[column.name] = affinity === 'DATETIME' ? text.trim() : text
    }
    return { values, errors }
  }

  const handleError = async (error: unknown) => {
    const message = getApiErrorMessage(error, mode === 'create' ? '新增失败' : '保存失败')
    if (error instanceof ApiError && error.status === 409) {
      const inFlight = /仍在处理中/.test(message)
      if (!inFlight) {
        setRequestId(newRequestId())
        const fresh = await onRefreshRows()
        const freshRow = fresh && row?.pk ? fresh.items.find((item) => item.pk === row.pk) : undefined
        if (freshRow) {
          setBaseVersion(freshRow.version)
          setConflict('该行已在其他会话被修改。草稿已保留，并载入最新行版本，请复核后重新提交。')
        } else {
          setConflict('该行已被修改、删除或不在当前页。草稿已保留，请刷新列表确认后再试。')
        }
      } else {
        setConflict('相同 request_id 的写入仍在处理中，请稍候查询写任务状态，不要重复提交。')
      }
      setSubmitError(message)
      return
    }
    setSubmitError(message)
    if (error instanceof ApiError) {
      // 后端已明确返回失败并登记任务；纠正后重试必须换新的 request_id。
      setRequestId(newRequestId())
      return
    }
    onUnknownOutcome(requestId)
    setSubmitError(`${message}；请求结果未知，已开始核对写任务，请勿立即重复提交。`)
  }

  const submit = async () => {
    if (busy || !dbId || !table) return
    if (mode === 'edit' && (!row?.pk || !baseVersion)) {
      setSubmitError('缺少行主键或版本，请刷新列表后重试。')
      return
    }
    const { values, errors } = buildValues()
    if (errors.length > 0) {
      setSubmitError(errors.join('；'))
      return
    }
    if (Object.keys(values).length === 0) {
      setSubmitError(mode === 'create' ? '请至少填写一个字段（留空字段不会提交）。' : '没有修改任何字段。')
      return
    }
    setBusy(true)
    setSubmitError(null)
    setConflict(null)
    try {
      const result =
        mode === 'create'
          ? await databaseApi.createRow(dbId, table, requestId, values)
          : await databaseApi.updateRow(dbId, table, row!.pk!, requestId, baseVersion, values)
      onCompleted(result)
      onOpenChange(false)
    } catch (error) {
      await handleError(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!busy) onOpenChange(next)
      }}
    >
      <DialogContent className="max-h-[88vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{mode === 'create' ? '新增行' : '编辑行'}</DialogTitle>
          <DialogDescription>
            <span className="font-mono">{table}</span>
            {' · '}
            {mode === 'create'
              ? '只提交填写过的字段；后端会执行领域校验并写前备份。'
              : '只提交改动过的字段，并携带原行 version；冲突时返回 409。'}
          </DialogDescription>
        </DialogHeader>

        {conflict && (
          <Alert variant="warning">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>写入冲突</AlertTitle>
            <AlertDescription>{conflict}</AlertDescription>
          </Alert>
        )}
        {submitError && (
          <Alert variant="destructive">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>未提交</AlertTitle>
            <AlertDescription>{submitError}</AlertDescription>
          </Alert>
        )}

        {mode === 'edit' && pkColumns.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 rounded-md border bg-muted/30 px-2.5 py-2 text-xs">
            <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
            <span className="text-muted-foreground">主键（不可修改）：</span>
            {pkColumns.map((column) => {
              const masked = row?.masked_fields.includes(column.name)
              return (
                <Badge key={column.name} variant="outline" className="font-mono">
                  {column.name}={masked ? '已脱敏' : formatCellValue(row?.values[column.name]) || 'NULL'}
                </Badge>
              )
            })}
          </div>
        )}

        {editableColumns.length === 0 ? (
          <Alert variant="warning">
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>没有可编辑字段</AlertTitle>
            <AlertDescription>
              该表的可写字段要么是敏感列、要么由数据库生成；页面不会提交敏感占位符。
            </AlertDescription>
          </Alert>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {editableColumns.map((column) => {
              const state = draft[column.name] ?? {
                text: '',
                bool: false,
                isNull: false,
                touched: false,
              }
              const affinity = columnAffinity(column.type)
              const booleanField = isBooleanField(column)
              const longText = affinity === 'TEXT' && isLongTextField(column)
              const unset = mode === 'create' && !state.touched
              const booleanValue = unset ? '__unset__' : state.isNull ? 'null' : state.bool ? 'true' : 'false'
              return (
                <div key={column.name} className={cn(longText && 'sm:col-span-2')}>
                  <div className="flex items-center justify-between gap-2">
                    <Label htmlFor={`db-field-${column.name}`} className="truncate font-mono text-xs">
                      {column.name}
                    </Label>
                    <span className="shrink-0 text-2xs text-muted-foreground">
                      {fieldHint(column, mode, affinity)}
                    </span>
                  </div>
                  <div className="mt-1 flex items-start gap-2">
                    {booleanField ? (
                      <Select
                        value={booleanValue}
                        disabled={busy}
                        onValueChange={(value) => {
                          if (value === '__unset__') {
                            updateField(column.name, { touched: false, isNull: false })
                          } else if (value === 'null') {
                            updateField(column.name, { touched: true, isNull: true })
                          } else {
                            updateField(column.name, {
                              touched: true,
                              isNull: false,
                              bool: value === 'true',
                            })
                          }
                        }}
                      >
                        <SelectTrigger id={`db-field-${column.name}`} className="h-9">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {mode === 'create' && (
                            <SelectItem value="__unset__">不写入（使用默认值）</SelectItem>
                          )}
                          {column.nullable && <SelectItem value="null">NULL</SelectItem>}
                          <SelectItem value="true">真 / 1</SelectItem>
                          <SelectItem value="false">假 / 0</SelectItem>
                        </SelectContent>
                      </Select>
                    ) : longText ? (
                      <Textarea
                        id={`db-field-${column.name}`}
                        rows={3}
                        value={state.isNull ? '' : state.text}
                        disabled={busy || state.isNull}
                        placeholder={state.isNull ? 'NULL' : mode === 'create' ? '留空则不提交该列' : ''}
                        onChange={(event) =>
                          updateField(column.name, {
                            text: event.target.value,
                            touched: true,
                            isNull: false,
                          })
                        }
                      />
                    ) : (
                      <Input
                        id={`db-field-${column.name}`}
                        className="h-9"
                        value={state.isNull ? '' : state.text}
                        disabled={busy || state.isNull}
                        inputMode={
                          affinity === 'INTEGER' || affinity === 'REAL' ? 'decimal' : undefined
                        }
                        placeholder={
                          state.isNull
                            ? 'NULL'
                            : affinity === 'DATETIME'
                              ? 'ISO 8601，例如 2026-01-01T00:00:00Z'
                              : mode === 'create'
                                ? '留空则不提交该列'
                                : ''
                        }
                        onChange={(event) =>
                          updateField(column.name, {
                            text: event.target.value,
                            touched: true,
                            isNull: false,
                          })
                        }
                      />
                    )}
                    {column.nullable && !booleanField && (
                      <label className="flex shrink-0 items-center gap-1.5 pt-2 text-xs text-muted-foreground">
                        <Checkbox
                          checked={state.isNull}
                          disabled={busy}
                          aria-label={`${column.name} 置空`}
                          onCheckedChange={(checked) =>
                            updateField(column.name, {
                              isNull: checked === true,
                              touched: true,
                              text: checked === true ? '' : state.text,
                            })
                          }
                        />
                        置空
                      </label>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {sensitiveColumns.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/5 px-2.5 py-2 text-xs">
            <Lock className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
            <span className="text-muted-foreground">敏感列默认脱敏且不可编辑：</span>
            {sensitiveColumns.map((column) => (
              <Badge key={column.name} variant="outline" className="font-mono">
                {column.name}
              </Badge>
            ))}
          </div>
        )}
        {generatedColumns.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            <Sparkles className="h-3.5 w-3.5" />
            自动生成列不提交：
            {generatedColumns.map((column) => (
              <Badge key={column.name} variant="outline" className="font-mono">
                {column.name}
              </Badge>
            ))}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <Button disabled={busy || editableColumns.length === 0} onClick={() => void submit()}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {busy ? '提交中…' : mode === 'create' ? '新增并写入' : '保存修改'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
