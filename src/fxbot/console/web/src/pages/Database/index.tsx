import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  Database as DatabaseIcon,
  Download,
  Filter,
  HardDrive,
  KeyRound,
  Loader2,
  Lock,
  Pencil,
  Plus,
  PlusCircle,
  RefreshCw,
  Search,
  Table2,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { BackupsDialog } from '@/components/database/BackupsDialog'
import { CsvImportDialog } from '@/components/database/CsvImportDialog'
import { RowEditorDialog } from '@/components/database/RowEditorDialog'
import { TaskStatusCard } from '@/components/database/TaskStatusCard'
import { columnLabel, tableLabel } from '@/components/database/labels'
import {
  formatCellValue,
  columnAffinity,
  hasWriteAction,
  isBooleanColumn,
  isTruthyDbValue,
  newRequestId,
  readonlyReason,
} from '@/components/database/helpers'
import { PinnedPage, pageStackClass } from '@/components/layout/PinnedPage'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { databaseApi, type DatabaseRowFilter, type DatabaseRowOrder } from '@/lib/api/database'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import type {
  DatabaseColumn,
  DatabaseInfo,
  DatabaseRow,
  DatabaseRows,
  DatabaseSchema,
  DatabaseTable,
  DatabaseTask,
  DatabaseWriteResult,
} from '@/lib/types/contracts'

type EditorState = { mode: 'create' | 'edit'; row: DatabaseRow | null }

interface TaskWatch {
  dbId: string
  taskId: string
}

function pageCount(total: number, perPage: number): number {
  return Math.max(1, Math.ceil(total / Math.max(1, perPage)))
}

export default function DatabasePage() {
  const [databases, setDatabases] = useState<DatabaseInfo[]>([])
  const [databasesLoading, setDatabasesLoading] = useState(true)
  const [databasesError, setDatabasesError] = useState<string | null>(null)
  const [dbId, setDbId] = useState('')

  const [tables, setTables] = useState<DatabaseTable[]>([])
  const [tablesLoading, setTablesLoading] = useState(false)
  const [tablesError, setTablesError] = useState<string | null>(null)
  const [tableName, setTableName] = useState('')
  const [dbMenuOpen, setDbMenuOpen] = useState(false)
  const [tableMenuOpen, setTableMenuOpen] = useState(false)
  const [tableQuery, setTableQuery] = useState('')

  const [schema, setSchema] = useState<DatabaseSchema | null>(null)
  const [schemaLoading, setSchemaLoading] = useState(false)
  const [schemaError, setSchemaError] = useState<string | null>(null)

  const [rows, setRows] = useState<DatabaseRows | null>(null)
  const [rowsLoading, setRowsLoading] = useState(false)
  const [rowsError, setRowsError] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const [perPage, setPerPage] = useState(50)
  const [searchInput, setSearchInput] = useState('')
  const [appliedSearch, setAppliedSearch] = useState('')
  const [order, setOrder] = useState<DatabaseRowOrder[]>([])
  const [filters, setFilters] = useState<DatabaseRowFilter[]>([])
  const [filterColumn, setFilterColumn] = useState('')
  const [filterValue, setFilterValue] = useState('')
  const [csvMenuOpen, setCsvMenuOpen] = useState(false)

  const [refreshTick, setRefreshTick] = useState(0)
  const [exporting, setExporting] = useState(false)

  const [editor, setEditor] = useState<EditorState | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [backupsOpen, setBackupsOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<DatabaseRow | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)

  const [taskView, setTaskView] = useState<DatabaseTask | null>(null)
  const [taskLookupError, setTaskLookupError] = useState<string | null>(null)
  const [taskWatch, setTaskWatch] = useState<TaskWatch | null>(null)

  const deleteRequestIdRef = useRef('')
  const dbIdRef = useRef(dbId)
  dbIdRef.current = dbId
  const refreshRowsRef = useRef<() => void>(() => {})

  /* ---------------- 元数据 ---------------- */

  useEffect(() => {
    let cancelled = false
    setDatabasesLoading(true)
    setDatabasesError(null)
    databaseApi
      .listDatabases()
      .then((result) => {
        if (cancelled) return
        setDatabases(result.items)
        setDbId((current) =>
          result.items.some((item) => item.id === current)
            ? current
            : result.items[0]?.id ?? '',
        )
      })
      .catch((error: unknown) => {
        if (!cancelled) setDatabasesError(getApiErrorMessage(error, '读取数据库列表失败'))
      })
      .finally(() => {
        if (!cancelled) setDatabasesLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [refreshTick])

  useEffect(() => {
    if (!dbId) {
      setTables([])
      setTablesLoading(false)
      setTableName('')
      return
    }
    let cancelled = false
    setTablesLoading(true)
    setTablesError(null)
    databaseApi
      .listTables(dbId)
      .then((result) => {
        if (cancelled) return
        setTables(result.items)
        setTableName((current) =>
          result.items.some((table) => table.name === current)
            ? current
            : result.items[0]?.name ?? '',
        )
      })
      .catch((error: unknown) => {
        if (!cancelled) setTablesError(getApiErrorMessage(error, '读取表列表失败'))
      })
      .finally(() => {
        if (!cancelled) setTablesLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [dbId, refreshTick])

  useEffect(() => {
    if (!dbId || !tableName) {
      setSchema(null)
      setSchemaLoading(false)
      setSchemaError(null)
      return
    }
    let cancelled = false
    setSchema(null)
    setSchemaLoading(true)
    setSchemaError(null)
    databaseApi
      .schema(dbId, tableName)
      .then((result) => {
        if (!cancelled) setSchema(result)
      })
      .catch((error: unknown) => {
        if (!cancelled) setSchemaError(getApiErrorMessage(error, '读取表结构失败'))
      })
      .finally(() => {
        if (!cancelled) setSchemaLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [dbId, tableName, refreshTick])

  /* ---------------- 行数据 ---------------- */

  const loadRows = useCallback(
    async (options?: { signal?: AbortSignal }): Promise<DatabaseRows | null> => {
      if (!dbId || !tableName) {
        setRows(null)
        setRowsLoading(false)
        setRowsError(null)
        return null
      }
      setRowsLoading(true)
      setRowsError(null)
      try {
        const result = await databaseApi.rows(
          dbId,
          tableName,
          {
            page,
            per_page: perPage,
            search: appliedSearch,
            order,
            filters,
          },
          { signal: options?.signal },
        )
        if (options?.signal?.aborted) return null
        setRows(result)
        return result
      } catch (error) {
        if (options?.signal?.aborted) return null
        setRowsError(getApiErrorMessage(error, '读取数据失败'))
        return null
      } finally {
        if (!options?.signal?.aborted) setRowsLoading(false)
      }
    },
    [dbId, tableName, page, perPage, appliedSearch, order, filters, refreshTick],
  )

  useEffect(() => {
    const controller = new AbortController()
    void loadRows({ signal: controller.signal })
    return () => controller.abort()
  }, [loadRows])

  useEffect(() => {
    refreshRowsRef.current = () => {
      void loadRows()
    }
  }, [loadRows])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const next = searchInput.trim()
      if (next === appliedSearch) return
      setAppliedSearch(next)
      setPage(1)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [searchInput, appliedSearch])

  /* ---------------- 写任务轮询 ---------------- */

  const beginTask = useCallback(
    (taskId: string, seed: DatabaseWriteResult | null) => {
      if (!taskId || !dbId) return
      setTaskLookupError(null)
      setTaskView(
        seed
          ? { id: taskId, status: 'succeeded', result: seed, error: null }
          : { id: taskId, status: 'running', result: null, error: null },
      )
      setTaskWatch({ dbId, taskId })
    },
    [dbId],
  )

  useEffect(() => {
    if (!taskWatch) return
    let cancelled = false
    let timer = 0
    let attempts = 0

    const tick = async () => {
      attempts += 1
      try {
        const task = await databaseApi.task(taskWatch.dbId, taskWatch.taskId)
        if (cancelled) return
        setTaskView(task)
        setTaskLookupError(null)
        if (task.status === 'running') {
          timer = window.setTimeout(() => void tick(), 1000)
        } else {
          setTaskWatch(null)
          if (taskWatch.dbId === dbIdRef.current) refreshRowsRef.current()
        }
      } catch (error) {
        if (cancelled) return
        if (error instanceof ApiError && error.status === 404) {
          setTaskLookupError('写任务不存在：请求可能未提交或被清理，请刷新列表确认后再操作。')
          setTaskView((current) =>
            current ?? {
              id: taskWatch.taskId,
              status: 'failed',
              result: null,
              error: '任务未登记',
            },
          )
          setTaskWatch(null)
          if (taskWatch.dbId === dbIdRef.current) refreshRowsRef.current()
          return
        }
        if (attempts < 5) {
          timer = window.setTimeout(() => void tick(), 1500)
        } else {
          setTaskLookupError(getApiErrorMessage(error, '查询写任务失败'))
          setTaskWatch(null)
        }
      }
    }

    timer = window.setTimeout(() => void tick(), 0)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [taskWatch])

  /* ---------------- 查询操作 ---------------- */

  const resetQuery = () => {
    setPage(1)
    setSearchInput('')
    setAppliedSearch('')
    setOrder([])
    setFilters([])
    setFilterColumn('')
    setFilterValue('')
  }

  const addFilter = () => {
    if (!schema || !filterColumn) return
    if (filters.length >= 16) {
      toast.warning('最多添加 16 个筛选条件')
      return
    }
    const value = filterValue.trim()
    if (!value) {
      toast.warning('请输入筛选值')
      return
    }
    const column = schema.columns.find((item) => item.name === filterColumn)
    const affinity = column ? columnAffinity(column.type) : 'TEXT'
    const operator: DatabaseRowFilter['operator'] =
      affinity === 'TEXT' || affinity === 'DATETIME' ? 'contains' : 'eq'
    setFilters((previous) => [...previous, { column: filterColumn, operator, value }])
    setPage(1)
    setFilterValue('')
  }

  const clearTask = () => {
    setTaskWatch(null)
    setTaskView(null)
    setTaskLookupError(null)
  }

  const handleDbChange = (next: string) => {
    if (next === dbId) return
    setDbId(next)
    setTableName('')
    setTables([])
    setTablesError(null)
    setSchema(null)
    setRows(null)
    setEditor(null)
    setImportOpen(false)
    setBackupsOpen(false)
    setDeleteTarget(null)
    resetQuery()
    clearTask()
  }

  const handleTableChange = (next: string) => {
    if (next === tableName) return
    setTableName(next)
    setSchema(null)
    setRows(null)
    setEditor(null)
    setImportOpen(false)
    setDeleteTarget(null)
    resetQuery()
    clearTask()
  }

  const toggleOrder = (column: string) => {
    setPage(1)
    setOrder((current) => {
      const existing = current.find((item) => item.column === column)
      if (!existing) return [{ column, direction: 'asc' }]
      if (existing.direction === 'asc') return [{ column, direction: 'desc' }]
      return []
    })
  }

  const clearSearch = () => {
    setSearchInput('')
    setAppliedSearch('')
    setPage(1)
  }

  /* ---------------- 写操作 ---------------- */

  const handleEditorCompleted = (result: DatabaseWriteResult) => {
    const created = editor?.mode === 'create'
    beginTask(result.task_id, result)
    setEditor(null)
    toast.success(created ? '新增已提交，正在核对写任务' : '修改已提交，正在核对写任务')
    refreshRowsRef.current()
  }

  const handleImportCompleted = (result: DatabaseWriteResult) => {
    beginTask(result.task_id, result)
    setImportOpen(false)
    toast.success(`CSV 已提交，影响 ${result.affected} 行，正在核对写任务`)
    refreshRowsRef.current()
  }

  const openDelete = (row: DatabaseRow) => {
    deleteRequestIdRef.current = newRequestId()
    setDeleteTarget(row)
  }

  const confirmDelete = async () => {
    if (!deleteTarget?.pk || !dbId || !tableName || deleteBusy) return
    const requestId = deleteRequestIdRef.current || newRequestId()
    deleteRequestIdRef.current = requestId
    setDeleteBusy(true)
    try {
      const result = await databaseApi.deleteRow(
        dbId,
        tableName,
        deleteTarget.pk,
        requestId,
        deleteTarget.version,
      )
      beginTask(result.task_id, result)
      toast.success('删除已提交，正在核对写任务')
      setDeleteTarget(null)
      if (rows && rows.items.length === 1 && page > 1) {
        setPage(page - 1)
      } else {
        refreshRowsRef.current()
      }
    } catch (error) {
      const message = getApiErrorMessage(error, '删除失败')
      toast.error(message)
      if (error instanceof ApiError) {
        deleteRequestIdRef.current = newRequestId()
        if (error.status === 409) {
          refreshRowsRef.current()
          setDeleteTarget(null)
        }
      } else {
        beginTask(requestId, null)
        setDeleteTarget(null)
      }
    } finally {
      setDeleteBusy(false)
    }
  }

  const exportCsv = async () => {
    if (!dbId || !tableName || exporting) return
    setExporting(true)
    try {
      const blob = await databaseApi.exportCsv(dbId, tableName)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `${dbId}-${tableName}.csv`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      toast.success('CSV 已开始下载')
    } catch (error) {
      toast.error(getApiErrorMessage(error, '导出 CSV 失败'))
    } finally {
      setExporting(false)
    }
  }

  /* ---------------- 派生状态 ---------------- */

  const dbLabel = databases.find((item) => item.id === dbId)?.label ?? dbId
  const tableActions = schema?.actions ?? tables.find((table) => table.name === tableName)?.actions ?? []
  const canCreate = tableActions.includes('create')
  const canUpdate = tableActions.includes('update')
  const canDelete = tableActions.includes('delete')
  const canImport = tableActions.includes('import')
  const canExport = tableActions.includes('export')
  const readonly = schema ? readonlyReason(schema) : null
  const total = rows?.total ?? 0
  const totalPages = pageCount(total, perPage)
  const activeOrder = order[0] ?? null

  const deleteDescription = useMemo(() => {
    if (!deleteTarget || !schema) return ''
    if (schema.primary_key.length === 0) return '该行'
    return schema.primary_key
      .map((name) => {
        const masked = deleteTarget.masked_fields.includes(name)
        const value = masked ? '已脱敏' : formatCellValue(deleteTarget.values[name]) || 'NULL'
        return `${name}=${value}`
      })
      .join(', ')
  }, [deleteTarget, schema])

  const renderCell = (column: DatabaseColumn, row: DatabaseRow): ReactNode => {
    if (row.masked_fields.includes(column.name)) {
      return (
        <Badge variant="outline" className="gap-1 whitespace-nowrap">
          <Lock className="h-3 w-3" />
          已脱敏
        </Badge>
      )
    }
    const value = row.values[column.name]
    if (value === null || value === undefined) {
      return <span className="text-muted-foreground">NULL</span>
    }
    if (isBooleanColumn(column) || (schema?.name === 'botops_targets' && column.name === 'pinned')) {
      const truthy = isTruthyDbValue(value)
      return <Badge variant={truthy ? 'secondary' : 'outline'}>{truthy ? '是' : '否'}</Badge>
    }
    const text = typeof value === 'boolean' ? (value ? '是' : '否') : String(value)
    return (
      <span className="block max-w-[280px] truncate font-mono text-xs" title={text}>
        {text === '' ? '空字符串' : text}
      </span>
    )
  }

  let rowsContent: ReactNode
  if (!tableName) {
    rowsContent = (
      <div className="p-3">
        <EmptyBlock
          title="选择一个表"
          description="从顶部下拉框选择要浏览的表；敏感列会自动脱敏。"
          icon={<Table2 className="h-8 w-8" />}
        />
      </div>
    )
  } else if ((rowsLoading || schemaLoading) && (!rows || !schema)) {
    rowsContent = (
      <div className="p-3">
        <LoadingBlock label="正在读取行数据…" rows={6} />
      </div>
    )
  } else if (!schema) {
    rowsContent = (
      <div className="p-3">
        <EmptyBlock
          title="表结构不可用"
          description={schemaError ?? '后端没有返回该表结构。'}
          icon={<DatabaseIcon className="h-8 w-8" />}
        />
      </div>
    )
  } else if (rowsError && !rows) {
    rowsContent = (
      <div className="p-3">
        <ErrorBlock message={rowsError} onRetry={() => void loadRows()} retrying={rowsLoading} />
      </div>
    )
  } else if (!rows || rows.items.length === 0) {
    rowsContent = (
      <div className="p-3">
        <EmptyBlock
          title={appliedSearch || filters.length > 0 ? '没有符合条件的数据' : '该表还没有数据'}
          description={
            appliedSearch || filters.length > 0
              ? '调整搜索关键字或筛选条件后再试。'
              : canCreate
                ? '可以新增行，或通过 CSV 导入数据。'
                : '该表目前只读，无法从页面新增数据。'
          }
          icon={<Table2 className="h-8 w-8" />}
        />
      </div>
    )
  } else {
    rowsContent = (
      <Table wrapperClassName="max-h-[62vh]">
        <TableHeader>
          <TableRow className="bg-muted/40">
            {schema.columns.map((column) => {
              const active = activeOrder?.column === column.name ? activeOrder.direction : null
              const isPrimary = schema.primary_key.includes(column.name)
              return (
                <TableHead key={column.name} className="min-w-[120px] whitespace-nowrap">
                  <button
                    type="button"
                    className="inline-flex max-w-full items-center gap-1 hover:text-foreground"
                    title={`${columnLabel(tableName, column.name)}（${column.name} · ${column.type || 'ANY'}）· 点击切换排序`}
                    onClick={() => toggleOrder(column.name)}
                  >
                    <span className="truncate">{columnLabel(tableName, column.name)}</span>
                    {isPrimary && (
                      <KeyRound className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
                    )}
                    {column.sensitive && <Lock className="h-3 w-3 shrink-0 text-amber-600" aria-hidden="true" />}
                    {active === 'asc' ? (
                      <ArrowUp className="h-3 w-3 shrink-0" />
                    ) : active === 'desc' ? (
                      <ArrowDown className="h-3 w-3 shrink-0" />
                    ) : (
                      <ArrowUpDown className="h-3 w-3 shrink-0 opacity-30" />
                    )}
                  </button>
                </TableHead>
              )
            })}
            {(canUpdate || canDelete) && (
              <TableHead className="w-24 text-right">操作</TableHead>
            )}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.items.map((row, rowIndex) => (
            <TableRow key={row.pk ?? `row-${rowIndex}`}>
              {schema.columns.map((column) => (
                <TableCell key={column.name} className="max-w-[300px] align-top">
                  {renderCell(column, row)}
                </TableCell>
              ))}
              {(canUpdate || canDelete) && (
                <TableCell className="text-right align-top">
                  <div className="flex items-center justify-end gap-1">
                    {canUpdate && (
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        aria-label="编辑行"
                        title={row.pk ? '编辑行' : '无主键，无法编辑'}
                        disabled={!row.pk}
                        onClick={() => setEditor({ mode: 'edit', row })}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                    )}
                    {canDelete && (
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-destructive hover:text-destructive"
                        aria-label="删除行"
                        title={row.pk ? '删除行' : '无主键，无法删除'}
                        disabled={!row.pk}
                        onClick={() => openDelete(row)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </TableCell>
              )}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    )
  }

  const header = (
    <AiPageHeader
      title="数据库管理"
      subtitle="浏览和管理数据库表"
    />
  )

  const toolbar = (
    <div className="space-y-2">
      <div className="flex flex-nowrap items-center gap-1.5 overflow-x-auto">
      <Popover
        open={dbMenuOpen}
        onOpenChange={(open) => {
          setDbMenuOpen(open)
          if (!open) setTableQuery('')
        }}
      >
        <PopoverTrigger asChild>
          <Button
            type="button"
            variant="outline"
            className="h-9 w-full justify-between gap-2 px-2.5 font-normal sm:w-[170px]"
            aria-label="选择数据库"
            disabled={databases.length === 0}
          >
            <span className="flex min-w-0 items-center gap-2">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/15 text-2xs font-semibold text-primary">
                {(dbLabel || '库').slice(0, 1).toUpperCase()}
              </span>
              <span className="truncate">{dbLabel || '选择数据库'}</span>
            </span>
            <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-64 p-2">
          <p className="px-2 pb-1 text-2xs font-medium text-muted-foreground">数据库</p>
          <div className="space-y-1">
            {databases.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  handleDbChange(item.id)
                  setDbMenuOpen(false)
                  setTableQuery('')
                }}
                className={cn(
                  'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors hover:bg-muted/70',
                  dbId === item.id && 'bg-accent font-medium text-accent-foreground',
                )}
              >
                <DatabaseIcon className="h-3.5 w-3.5 shrink-0 text-primary/80" />
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                <span className="shrink-0 font-mono text-2xs text-muted-foreground">{item.id}</span>
              </button>
            ))}
          </div>
        </PopoverContent>
      </Popover>

      <Popover
        open={tableMenuOpen}
        onOpenChange={(open) => {
          setTableMenuOpen(open)
          if (!open) setTableQuery('')
        }}
      >
        <PopoverTrigger asChild>
          <Button
            type="button"
            variant="outline"
            className="h-9 w-full justify-between gap-2 px-2.5 font-normal sm:w-[170px]"
            aria-label="选择数据表"
            disabled={tablesLoading && tables.length === 0}
          >
            <span className="flex min-w-0 items-center gap-2">
              <DatabaseIcon className="h-4 w-4 shrink-0 text-muted-foreground" />
              <span className="truncate">
                {tableName ? tableLabel(tableName) : tablesLoading ? '读取表中…' : '选择数据表'}
              </span>
            </span>
            <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-72 p-2">
          <div className="relative mb-2">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={tableQuery}
              onChange={(event) => setTableQuery(event.target.value)}
              placeholder="搜索数据表"
              aria-label="搜索数据表"
              className="h-9 pl-7 text-xs"
              autoFocus
            />
          </div>
          <div className="max-h-72 space-y-1 overflow-y-auto">
            {tablesLoading ? (
              <p className="px-2 py-4 text-center text-xs text-muted-foreground">正在读取数据表…</p>
            ) : tables
                .filter((table) => {
                  const keyword = tableQuery.trim().toLowerCase()
                  if (!keyword) return true
                  return (
                    table.name.toLowerCase().includes(keyword) ||
                    tableLabel(table.name).toLowerCase().includes(keyword)
                  )
                })
                .map((table) => (
                  <button
                    key={table.name}
                    type="button"
                    onClick={() => {
                      handleTableChange(table.name)
                      setTableMenuOpen(false)
                      setTableQuery('')
                    }}
                    className={cn(
                      'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors hover:bg-muted/70',
                      tableName === table.name && 'bg-accent font-medium text-accent-foreground',
                    )}
                  >
                    <Table2 className="h-3.5 w-3.5 shrink-0 text-primary/80" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{tableLabel(table.name)}</span>
                      <span className="block truncate font-mono text-2xs text-muted-foreground">
                        {table.name}
                      </span>
                    </span>
                    {!hasWriteAction(table.actions) && (
                      <span className="shrink-0 text-2xs text-muted-foreground">只读</span>
                    )}
                  </button>
                ))}
            {!tablesLoading && tables.length === 0 && (
              <p className="px-2 py-4 text-center text-xs text-muted-foreground">该库没有可展示的表</p>
            )}
          </div>
        </PopoverContent>
      </Popover>

      {tablesError && (
        <span className="max-w-full truncate text-xs text-destructive" title={tablesError}>
          {tablesError}
        </span>
      )}

      <div className="relative w-full sm:w-56">
        <Input
          value={searchInput}
          className={cn(
            'h-9 w-full pl-3 focus-visible:!border-primary focus-visible:!ring-0 focus-visible:!ring-offset-0',
            searchInput ? 'pr-14' : 'pr-9',
          )}
          placeholder="搜索..."
          aria-label="搜索当前表"
          onChange={(event) => setSearchInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              setAppliedSearch(searchInput.trim())
              setPage(1)
            }
          }}
        />
        {searchInput && (
          <button
            type="button"
            className="absolute right-10 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
            aria-label="清空搜索"
            onClick={clearSearch}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
        <button
          type="button"
          className="absolute inset-y-0 right-0 flex w-9 items-center justify-center rounded-r-md border-l border-border text-muted-foreground transition-colors hover:bg-muted/40 hover:text-foreground"
          aria-label="搜索"
          onClick={() => {
            setAppliedSearch(searchInput.trim())
            setPage(1)
          }}
        >
          <Search className="h-4 w-4" />
        </button>
      </div>

      {schema && schema.columns.length > 0 && (
        <>
          <Select value={filterColumn || undefined} onValueChange={setFilterColumn}>
            <SelectTrigger className="h-9 w-full sm:w-32" aria-label="筛选列">
              <Filter className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
              <SelectValue placeholder="筛选列" />
            </SelectTrigger>
            <SelectContent>
              {schema.columns.map((column) => (
                <SelectItem key={column.name} value={column.name}>
                  {columnLabel(tableName, column.name)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {filterColumn && (
            <>
              <Input
                value={filterValue}
                onChange={(event) => setFilterValue(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') addFilter()
                }}
                placeholder="筛选值"
                aria-label="筛选值"
                className="h-9 w-full sm:w-28"
              />
              <Button
                type="button"
                variant="outline"
                size="icon"
                className="h-9 w-9 shrink-0"
                title="添加筛选条件"
                aria-label="添加筛选条件"
                onClick={addFilter}
              >
                <PlusCircle className="h-4 w-4" />
              </Button>
            </>
          )}
        </>
      )}

      {order.length > 0 && (
        <Button
          variant="ghost"
          size="sm"
          className="h-9"
          onClick={() => {
            setOrder([])
            setPage(1)
          }}
        >
          <X className="h-3.5 w-3.5" />
          清除排序
        </Button>
      )}

      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        <Popover open={csvMenuOpen} onOpenChange={setCsvMenuOpen}>
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm" className="h-9 px-2.5">
              <Download className="h-3.5 w-3.5" />
              CSV
              <ChevronDown className="h-3.5 w-3.5 opacity-70" />
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-44 p-1">
            <button
              type="button"
              disabled={!canImport || !schema}
              title={!canImport ? readonly ?? '该表不允许 CSV 导入' : undefined}
              onClick={() => {
                setCsvMenuOpen(false)
                setImportOpen(true)
              }}
              className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors hover:bg-muted/70 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Upload className="h-3.5 w-3.5" />
              导入 CSV
            </button>
            <button
              type="button"
              disabled={!canExport || !tableName || exporting}
              title={!canExport ? readonly ?? '该表不允许导出' : undefined}
              onClick={() => {
                setCsvMenuOpen(false)
                void exportCsv()
              }}
              className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors hover:bg-muted/70 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {exporting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Download className="h-3.5 w-3.5" />
              )}
              {exporting ? '导出中…' : '导出 CSV'}
            </button>
          </PopoverContent>
        </Popover>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-9 px-2.5"
          onClick={() => setRefreshTick((value) => value + 1)}
          disabled={databasesLoading || tablesLoading || rowsLoading}
        >
          <RefreshCw
            className={cn('h-3.5 w-3.5', (databasesLoading || rowsLoading) && 'animate-spin')}
          />
          刷新
        </Button>
        <Button variant="outline" size="sm" className="h-9 px-2.5" disabled={!dbId} onClick={() => setBackupsOpen(true)}>
          <HardDrive className="h-3.5 w-3.5" />
          备份
        </Button>
        <Button
          size="sm"
          className="h-9 px-2.5"
          disabled={!canCreate || !schema}
          title={!canCreate ? readonly ?? '该表不允许新增行' : undefined}
          onClick={() => setEditor({ mode: 'create', row: null })}
        >
          <Plus className="h-3.5 w-3.5" />
          新增
        </Button>
      </div>
      </div>
      {filters.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {filters.map((filter, index) => (
            <Badge key={`${filter.column}-${index}`} variant="secondary" className="gap-1 font-normal">
              {columnLabel(tableName, filter.column)}:{' '}
              {filter.operator === 'is_null' ? '为空' : String(filter.value ?? '')}
              <button
                type="button"
                className="ml-0.5 rounded hover:text-destructive"
                aria-label="移除筛选条件"
                onClick={() => {
                  setFilters((previous) => previous.filter((_, idx) => idx !== index))
                  setPage(1)
                }}
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 text-xs"
            onClick={() => {
              setFilters([])
              setPage(1)
            }}
          >
            清空筛选
          </Button>
        </div>
      )}
    </div>
  )

  let body: ReactNode
  if (databasesLoading && databases.length === 0) {
    body = <LoadingBlock label="正在读取注册数据库…" rows={4} />
  } else if (databasesError && databases.length === 0) {
    body = (
      <ErrorBlock
        message={databasesError}
        onRetry={() => setRefreshTick((value) => value + 1)}
        retrying={databasesLoading}
      />
    )
  } else if (databases.length === 0) {
    body = (
      <EmptyBlock
        title="没有可浏览的数据库"
        description="后端注册表只展示 FxBot 核心库和插件显式注册的库；不会扫描磁盘，也不展示历史、日志或 A-Memorix 库。"
        icon={<DatabaseIcon className="h-8 w-8" />}
      />
    )
  } else {
    body = (
      <div className={cn('min-w-0', pageStackClass)}>
          {(taskView || taskLookupError) && (
            <TaskStatusCard
              task={taskView}
              lookupError={taskLookupError}
              onDismiss={clearTask}
            />
          )}

          <Card className="overflow-hidden">
            <CardHeader className="gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                  <Table2 className="h-4 w-4 shrink-0 text-muted-foreground" />
                  <span className="truncate">{tableName ? tableLabel(tableName) : '未选择表'}</span>
                  {tableName && (
                    <span className="truncate font-mono text-xs font-normal text-muted-foreground">
                      {tableName}
                    </span>
                  )}
                  {schema && !hasWriteAction(schema.actions) && (
                    <Badge variant="outline" title={readonly ?? undefined}>
                      只读
                    </Badge>
                  )}
                  {rowsLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
                </CardTitle>
                <p className="mt-1 text-xs text-muted-foreground">
                  {rows
                    ? `共 ${rows.total} 行 · 第 ${page} / ${totalPages} 页 · 每页 ${rows.per_page} 行`
                    : '分页读取，每页 50 或 200 行'}
                  {filters.length > 0 ? ` · ${filters.length} 个筛选条件` : ''}
                  {activeOrder ? ` · 按 ${activeOrder.column} ${activeOrder.direction === 'asc' ? '升序' : '降序'}` : ''}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                className="h-9 shrink-0"
                disabled={!tableName || rowsLoading}
                onClick={() => void loadRows()}
              >
                <RefreshCw className={cn('h-3.5 w-3.5', rowsLoading && 'animate-spin')} />
                刷新当前页
              </Button>
            </CardHeader>
            <CardContent className="p-0">
              {rowsError && rows && (
                <div className="p-3 pb-0">
                  <ErrorBlock message={rowsError} onRetry={() => void loadRows()} retrying={rowsLoading} />
                </div>
              )}
              {rowsContent}
              {rows && rows.total > 0 && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t px-3 py-2 text-xs">
                    <span className="text-muted-foreground">
                      共 {rows.total} 行 · 导出 CSV 时会对 =、+、-、@ 等公式前缀加单引号转义
                    </span>
                    <div className="flex items-center gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-9"
                        disabled={page <= 1 || rowsLoading}
                        onClick={() => setPage((value) => Math.max(1, value - 1))}
                      >
                        上一页
                      </Button>
                      <span className="tabular-nums text-muted-foreground">
                        第 {page} / {totalPages} 页
                      </span>
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-9"
                        disabled={page >= totalPages || rowsLoading}
                        onClick={() => setPage((value) => Math.min(totalPages, value + 1))}
                      >
                        下一页
                      </Button>
                      <Select
                        value={String(perPage)}
                        onValueChange={(value) => {
                          setPerPage(Number(value))
                          setPage(1)
                        }}
                      >
                        <SelectTrigger className="h-9 w-[100px] text-xs" aria-label="每页条数">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="50">每页 50</SelectItem>
                          <SelectItem value="200">每页 200</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                </>
              )}
            </CardContent>
          </Card>
      </div>
    )
  }

  return (
    <>
      <PinnedPage header={header} toolbar={toolbar}>
        {body}
      </PinnedPage>

      {schema && editor && (
        <RowEditorDialog
          open
          mode={editor.mode}
          dbId={dbId}
          table={tableName}
          schema={schema}
          row={editor.row}
          onOpenChange={(open) => {
            if (!open) setEditor(null)
          }}
          onCompleted={handleEditorCompleted}
          onUnknownOutcome={(taskId) => beginTask(taskId, null)}
          onRefreshRows={() => loadRows()}
        />
      )}

      {schema && importOpen && (
        <CsvImportDialog
          open
          dbId={dbId}
          table={tableName}
          schema={schema}
          onOpenChange={setImportOpen}
          onCompleted={handleImportCompleted}
          onUnknownOutcome={(taskId) => beginTask(taskId, null)}
        />
      )}

      <BackupsDialog
        open={backupsOpen}
        dbId={dbId}
        dbLabel={dbLabel}
        onOpenChange={setBackupsOpen}
        onTask={(taskId) => beginTask(taskId, null)}
      />

      <ConfirmDialog
        open={!!deleteTarget}
        onOpenChange={(open) => {
          if (!open && !deleteBusy) setDeleteTarget(null)
        }}
        title={`删除行 · ${tableName}`}
        description={
          deleteTarget ? (
            <>
              确定删除 <span className="font-mono">{deleteDescription || '该行'}</span>？
              删除前会自动备份，操作会写入后端审计且无法从页面撤销。
            </>
          ) : (
            ''
          )
        }
        confirmLabel="删除"
        destructive
        loading={deleteBusy}
        onConfirm={() => void confirmDelete()}
      />
    </>
  )
}
