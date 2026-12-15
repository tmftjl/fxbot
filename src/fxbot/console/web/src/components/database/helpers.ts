import type { DatabaseColumn, DatabaseSchema, DatabaseTable, DbAction } from '@/lib/types/contracts'

export type ColumnAffinity = 'INTEGER' | 'REAL' | 'BOOLEAN' | 'DATETIME' | 'BLOB' | 'TEXT'

export const ACTION_LABELS: Record<DbAction, string> = {
  create: '新增',
  update: '修改',
  delete: '删除',
  import: 'CSV 导入',
  export: 'CSV 导出',
}

export const WRITE_ACTIONS: DbAction[] = ['create', 'update', 'delete', 'import']

/** 与后端 `_affinity` 保持一致的宽松类型判断。 */
export function columnAffinity(type: string): ColumnAffinity {
  const declared = String(type || '').toUpperCase()
  if (declared.includes('INT')) return 'INTEGER'
  if (['REAL', 'FLOA', 'DOUB', 'NUMERIC', 'DECIMAL'].some((token) => declared.includes(token))) {
    return 'REAL'
  }
  if (declared.includes('BOOL')) return 'BOOLEAN'
  if (declared.includes('DATE') || declared.includes('TIME')) return 'DATETIME'
  if (declared.includes('BLOB') || declared.includes('BINARY')) return 'BLOB'
  return 'TEXT'
}

export function isWriteAction(action: DbAction): boolean {
  return WRITE_ACTIONS.includes(action)
}

export function hasWriteAction(actions: DbAction[] | undefined): boolean {
  return (actions ?? []).some((action) => isWriteAction(action))
}

/** 只读原因用于按钮 title 与表结构提示，最终以后端校验为准。 */
export function readonlyReason(table: Pick<DatabaseTable | DatabaseSchema, 'primary_key' | 'actions'>): string | null {
  if (hasWriteAction(table.actions)) return null
  if (table.primary_key.length === 0) {
    return '该表没有稳定主键，后端只开放浏览和导出，无法定位、新增、修改或删除单行。'
  }
  return '该表未登记写入处理器或处于只读策略，仅开放浏览与导出；后端会强制校验。'
}

/** 生成写入任务 request_id；同一任务重试时由调用方复用。 */
export function newRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  const bytes = new Uint8Array(16)
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes)
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256)
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

export function formatEpochSeconds(value: number): string {
  if (!Number.isFinite(value)) return '-'
  return new Date(value * 1000).toLocaleString('zh-CN', { hour12: false })
}

export function formatCellValue(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  return String(value)
}

export function isBooleanColumn(column: DatabaseColumn): boolean {
  return columnAffinity(column.type) === 'BOOLEAN'
}

export function isTruthyDbValue(value: unknown): boolean {
  return value === true || value === 1 || value === '1' || value === 'true'
}

export function isLongTextField(column: DatabaseColumn): boolean {
  return /(remark|summary|content|json|data|text|description|rule|prompt|memory)/i.test(column.name)
}
