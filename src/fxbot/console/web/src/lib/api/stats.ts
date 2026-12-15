import { api, type RequestOptions } from './client'
import type {
  StatsCoverage,
  StatsDailyPage,
  StatsHealth,
  StatsOverview,
  StatsQuery,
  StatsRanking,
} from '../types/contracts'

/* ---------------- 旧统计口径（/stats/today、/stats/history、/stats/model_usage） ---------------- */

export interface BotStats {
  total_sent: number
  group?: {
    count: number
    targets: Record<string, number>
  }
  private?: {
    count: number
    targets: Record<string, number>
  }
}

export interface StatsToday {
  bots: Record<string, BotStats>
}

export interface StatsHistoryDay {
  date: string
  sent: number
  group: number
  private: number
}

export interface StatsHistory {
  days: number
  items: StatsHistoryDay[]
}

export interface ModelUsageModel {
  model_name: string
  provider_name: string
  request_count: number
  failure_count: number
  avg_duration: number | null
  failure_rate: number
}

export interface ModelUsageTask {
  task_name: string
  request_count: number
  failure_count: number
  avg_duration: number | null
  failure_rate: number
  models: ModelUsageModel[]
}

export interface ModelUsage {
  hours: number
  request_count: number
  tasks: ModelUsageTask[]
}

function statsQuery(query: StatsQuery): Record<string, string> {
  const params: Record<string, string> = { from: query.from, to: query.to }
  if (query.platform) params.platform = query.platform
  if (query.bot_id) params.bot_id = query.bot_id
  if (query.kind) params.kind = query.kind
  if (query.target_id) params.target_id = query.target_id
  return params
}

export interface StatsDashboard {
  date: string
  dau: number
  mau: number
  new_users: number
  retained_users: number
  other_monthly_users: number
  dag: number
  mag: number
}

export interface StatsDailyOptions {
  limit?: number
  cursor?: string
  signal?: AbortSignal
}

export type RankingDimension = StatsRanking['dimension']

export const statsApi = {
  today: (options?: RequestOptions) => api.get<StatsToday>('/stats/today', options),
  history: (days = 14, options?: RequestOptions) =>
    api.get<StatsHistory>('/stats/history', { ...options, query: { days } }),
  modelUsage: (hours = 24, options?: RequestOptions) =>
    api.get<ModelUsage>('/stats/model_usage', { ...options, query: { hours } }),
  overview: (query: StatsQuery, options?: RequestOptions) =>
    api.get<StatsOverview>('/stats/overview', { ...options, query: statsQuery(query) }),
  dashboard: (day: string, query: { platform?: string; bot_id?: string } = {}, options?: RequestOptions) =>
    api.get<StatsDashboard>('/stats/dashboard', {
      ...options,
      query: {
        date: day,
        platform: query.platform,
        bot_id: query.bot_id,
      },
    }),
  daily: (query: StatsQuery, options: StatsDailyOptions = {}) =>
    api.get<StatsDailyPage>('/stats/daily', {
      signal: options.signal,
      query: {
        ...statsQuery(query),
        limit: options.limit ?? 100,
        ...(options.cursor ? { cursor: options.cursor } : {}),
      },
    }),
  ranking: (
    dimension: RankingDimension,
    query: StatsQuery,
    options: { limit?: number; signal?: AbortSignal } = {},
  ) =>
    api.get<StatsRanking>('/stats/ranking', {
      signal: options.signal,
      query: {
        ...statsQuery(query),
        dimension,
        limit: options.limit ?? 20,
      },
    }),
  health: (options?: RequestOptions) => api.get<StatsHealth>('/stats/health', options),
}

/* ---------------- 系统状态 ---------------- */

export interface SystemStatus {
  available: boolean
  version?: string
  cpu?: {
    percent: number | null
    count: number
    physical: number
    freq_mhz: number | null
    history: number[]
  }
  memory?: {
    percent: number | null
    used: number
    total: number
    history: number[]
  }
  swap?: { percent: number | null; used: number; total: number }
  disks?: Array<{ mount: string; percent: number | null; used: number; total: number }>
  network?: {
    upload: number
    download: number
    total_upload: number
    total_download: number
  }
  process?: { rss: number; threads: number; uptime: number }
  system?: {
    platform: string
    release: string
    machine: string
    python: string
    uptime: number
  }
}

export const systemApi = {
  status: (options?: RequestOptions) => api.get<SystemStatus>('/system/status', options),
}

/* ---------------- 会员概览 ---------------- */

export interface MembershipGroup {
  id: number
  group_id: string
  expiry: string
  expires_at: string | null
  status: string
  managed_by_bot: string
  remark: string
  created_at: string
  updated_at: string
}

export type MembershipData = Record<string, MembershipGroup>

export const membershipApi = {
  data: (options?: RequestOptions) => api.get<MembershipData>('/membership/data', options),
}

/* ---------------- 在线 Bot ---------------- */

export interface OnlineBot {
  self_id: string
  adapter: string
}

export interface BotsResponse {
  bots: OnlineBot[]
}

export const botsApi = {
  list: (options?: RequestOptions) => api.get<BotsResponse>('/bots', options),
}

/* ---------------- 缓存 ---------------- */

export interface CacheDomain {
  domain: string
  entries: number
  hits: number
  misses: number
  evictions: number
  expired: number
  sets: number
  bytes: number
  hit_rate: number
}

export interface CacheStats {
  process: {
    rss: number | null
    cache_bytes: number
    entries: number
  }
  domains: CacheDomain[]
}

export interface CacheKey {
  key: string
  bytes: number
  ttl: number | null
  created_at: number
  accessed_at: number
}

export interface CacheKeys {
  domain: string
  total: number
  keys: CacheKey[]
}

export type CacheClearPayload =
  | { scope: 'all' }
  | { scope: 'domain'; domain: string }
  | { scope: 'key'; key: string }

export interface CacheClearResult {
  scope: CacheClearPayload['scope']
  domain?: string
  key?: string
  removed: number | null
}

export const cacheApi = {
  stats: (options?: RequestOptions) => api.get<CacheStats>('/cache', options),
  keys: (domain: string, limit = 200, options?: RequestOptions) =>
    api.get<CacheKeys>('/cache/keys', {
      ...options,
      query: { domain, limit },
    }),
  clear: (payload: CacheClearPayload, options?: RequestOptions) =>
    api.post<CacheClearResult>('/cache/clear', payload, options),
}

/* ---------------- 覆盖信息辅助 ---------------- */

export function hasCoverageGap(coverage: StatsCoverage | null | undefined): boolean {
  if (!coverage) return false
  return !coverage.complete || coverage.missing_dimensions.length > 0
}
