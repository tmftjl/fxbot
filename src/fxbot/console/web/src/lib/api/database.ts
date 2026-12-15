import { api, type RequestOptions } from './client'
import type {
  CsvPreview,
  DatabaseInfo,
  DatabaseRows,
  DatabaseSchema,
  DatabaseTable,
  DatabaseTask,
  DatabaseWriteResult,
  DbValue,
} from '../types/contracts'

/** 与后端 `_parse_order` 的冻结格式一致。 */
export interface DatabaseRowOrder {
  column: string
  direction: 'asc' | 'desc'
}

/** 与后端 `_parse_filters` 的冻结格式一致。 */
export interface DatabaseRowFilter {
  column: string
  operator: 'eq' | 'contains' | 'is_null'
  value?: DbValue
}

export interface DatabaseRowsQuery {
  page: number
  per_page: number
  search?: string
  order?: DatabaseRowOrder[]
  filters?: DatabaseRowFilter[]
}

export interface DatabaseBackup {
  id: string
  created_at: number
}

function segment(value: string): string {
  return encodeURIComponent(value)
}

function rowsQuery(query: DatabaseRowsQuery): Record<string, string> {
  const params: Record<string, string> = {
    page: String(query.page),
    per_page: String(query.per_page),
  }
  const search = String(query.search ?? '').trim()
  if (search) params.search = search
  if (query.order && query.order.length > 0) params.order = JSON.stringify(query.order)
  if (query.filters && query.filters.length > 0) {
    params.filters = JSON.stringify(
      query.filters.map((filter) =>
        filter.operator === 'is_null'
          ? { column: filter.column, operator: filter.operator }
          : { column: filter.column, operator: filter.operator, value: filter.value },
      ),
    )
  }
  return params
}

function tablePath(dbId: string, table: string): string {
  return `/database/${segment(dbId)}/table/${segment(table)}`
}

/** 数据库页 API：全部基于后端注册表与冻结契约，不接受任意路径。 */
export const databaseApi = {
  listDatabases(options?: RequestOptions) {
    return api.get<{ items: DatabaseInfo[] }>('/database/databases', options)
  },

  listTables(dbId: string, options?: RequestOptions) {
    return api.get<{ items: DatabaseTable[] }>(`/database/${segment(dbId)}/tables`, options)
  },

  schema(dbId: string, table: string, options?: RequestOptions) {
    return api.get<DatabaseSchema>(tablePath(dbId, table), options)
  },

  rows(dbId: string, table: string, query: DatabaseRowsQuery, options?: RequestOptions) {
    return api.get<DatabaseRows>(`${tablePath(dbId, table)}/rows`, {
      ...options,
      query: rowsQuery(query),
    })
  },

  createRow(dbId: string, table: string, requestId: string, values: Record<string, DbValue>) {
    return api.post<DatabaseWriteResult>(`${tablePath(dbId, table)}/rows`, {
      request_id: requestId,
      values,
    })
  },

  updateRow(
    dbId: string,
    table: string,
    pk: string,
    requestId: string,
    version: string,
    values: Record<string, DbValue>,
  ) {
    return api.put<DatabaseWriteResult>(`${tablePath(dbId, table)}/rows/${segment(pk)}`, {
      request_id: requestId,
      version,
      values,
    })
  },

  deleteRow(dbId: string, table: string, pk: string, requestId: string, version: string) {
    return api.delete<DatabaseWriteResult>(`${tablePath(dbId, table)}/rows/${segment(pk)}`, {
      query: { request_id: requestId, version },
    })
  },

  previewCsv(dbId: string, table: string, file: File) {
    const form = new FormData()
    form.append('mode', 'preview')
    form.append('file', file)
    return api.postForm<CsvPreview>(`${tablePath(dbId, table)}/import.csv`, form)
  },

  commitCsv(dbId: string, table: string, previewId: string, requestId: string) {
    const form = new FormData()
    form.append('mode', 'commit')
    form.append('preview_id', previewId)
    form.append('request_id', requestId)
    return api.postForm<DatabaseWriteResult>(`${tablePath(dbId, table)}/import.csv`, form)
  },

  exportCsv(dbId: string, table: string) {
    return api.download(`${tablePath(dbId, table)}/export.csv`)
  },

  listBackups(dbId: string, options?: RequestOptions) {
    return api.get<{ items: DatabaseBackup[] }>(`/database/${segment(dbId)}/backups`, options)
  },

  createBackup(dbId: string, requestId: string) {
    return api.post<{ backup_id: string }>(`/database/${segment(dbId)}/backup`, {
      request_id: requestId,
    })
  },

  task(dbId: string, taskId: string, options?: RequestOptions) {
    return api.get<DatabaseTask>(
      `/database/${segment(dbId)}/tasks/${segment(taskId)}`,
      options,
    )
  },
}
