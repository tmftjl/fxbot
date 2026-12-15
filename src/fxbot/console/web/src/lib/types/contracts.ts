export interface StatsQuery {
  from: string
  to: string
  platform?: string
  bot_id?: string
  kind?: 'group' | 'private'
  target_id?: string
}

export interface StatsMetrics {
  received: number | null
  sent: number
  failed: number | null
  denied: number | null
  active_users: number | null
  active_groups: number | null
  model_calls: number
  model_failures: number
  input_tokens: number | null
  output_tokens: number | null
}

export interface StatsCoverage {
  source: 'legacy' | 'events' | 'mixed'
  cutover_at: number | null
  complete: boolean
  missing_dimensions: string[]
}

export interface StatsOverview {
  from: string
  to: string
  metrics: StatsMetrics
  coverage: StatsCoverage
}

export interface StatsDailyRow {
  day: string
  platform: string
  bot_id: string
  kind: string
  target_id: string
  metrics: StatsMetrics
}

export interface StatsDailyPage {
  items: StatsDailyRow[]
  next_cursor: string | null
  has_more: boolean
  coverage: StatsCoverage
}

export interface StatsRanking {
  dimension: 'group' | 'user' | 'route'
  metric: 'received'
  items: Array<{ key: string; name: string; count: number }>
  coverage: StatsCoverage
}

export interface StatsHealth {
  queue_size: number
  queue_capacity: number
  dropped: number
  write_failures: number
  last_flushed_at: number | null
  aggregation_watermark: number
  degraded_since: number | null
}

export type DbValue = string | number | boolean | null
export type DbAction = 'create' | 'update' | 'delete' | 'import' | 'export'

export interface DatabaseInfo {
  id: string
  label: string
}

export interface DatabaseTable {
  name: string
  primary_key: string[]
  actions: DbAction[]
}

export interface DatabaseColumn {
  name: string
  type: string
  nullable: boolean
  generated: boolean
  sensitive: boolean
  writable: boolean
}

export interface DatabaseSchema extends DatabaseTable {
  columns: DatabaseColumn[]
}

export interface DatabaseRow {
  pk: string | null
  version: string
  values: Record<string, DbValue>
  masked_fields: string[]
}

export interface DatabaseRows {
  items: DatabaseRow[]
  total: number
  page: number
  per_page: number
}

export interface DatabaseWriteResult {
  task_id: string
  backup_id: string
  affected: number
  row: DatabaseRow | null
  warnings: string[]
}

export interface CsvPreview {
  preview_id: string
  expires_at: number
  row_count: number
  errors: Array<{ row: number; field: string | null; message: string }>
}

export interface DatabaseTask {
  id: string
  status: 'running' | 'succeeded' | 'failed'
  result: DatabaseWriteResult | null
  error: string | null
}
