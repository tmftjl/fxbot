import { api, sseUrl, type RequestOptions } from './client'

/* ---------------- 适配器 ---------------- */

export interface QQBotPayload {
  secret: string
  mode: 'webhook' | 'websocket'
  bot_user_id: string
  intents: number
  verify_webhook?: boolean
  api_base?: string
  auth_url?: string
  gateway_url?: string | null
  shard?: [number, number] | null
}

export interface RuntimeConfigPayload {
  token: string
  host: string
  port: number
  action_timeout: number
  max_pending: number
  close_timeout: number
  qq_bots: Record<string, QQBotPayload>
  disabled_bots: string[]
}

export interface AdapterStatus {
  adapter: string
  self_id: string
}

export interface AdapterConfigResponse {
  config: RuntimeConfigPayload
  revision: string
  online: AdapterStatus[]
  warning?: string | null
}

export const adaptersApi = {
  get: (options?: RequestOptions) => api.get<AdapterConfigResponse>('/adapters', options),
  save: (config: RuntimeConfigPayload, baseRevision: string) =>
    api.put<AdapterConfigResponse>('/adapters', { config, base_revision: baseRevision }),
  switchBot: (bot: string, enabled: boolean) =>
    api.put<AdapterConfigResponse>('/adapters/bots/switch', { bot, enabled }),
}

/* ---------------- 动态配置 ---------------- */

export interface SchemaItem {
  field?: string
  label: string
  helpMessage?: string
  bottomHelpMessage?: string
  component: string
  componentProps?: Record<string, unknown>
  required?: boolean
  default?: unknown
  rules?: Array<Record<string, unknown>>
}

export interface ConfigCard {
  key: string
  title: string
  desc?: string
  category?: string
  schemas: SchemaItem[]
}

export interface ConfigTab {
  key: string
  title: string
  order?: number
  dataKey?: string
  cards: ConfigCard[]
}

export type ConfigDocument = Record<string, unknown>

export interface ConfigSnapshot {
  configs: ConfigDocument
  revisions: Record<string, string>
}

export const configApi = {
  getTabs: (options?: RequestOptions) => api.get<ConfigTab[]>('/config/tabs', options),
  getConfig: async (options?: RequestOptions): Promise<ConfigSnapshot> => {
    const raw = await api.get<Record<string, unknown>>('/config', options)
    const revisions =
      raw.revisions && typeof raw.revisions === 'object'
        ? (raw.revisions as Record<string, string>)
        : {}
    const { revisions: _revisions, ...configs } = raw
    void _revisions
    return { configs, revisions }
  },
  save: (configs: ConfigDocument, baseRevisions: Record<string, string>) =>
    api.put<{ success: true; revisions?: Record<string, string> }>('/config', {
      ...configs,
      base_revisions: baseRevisions,
    }),
}

/* ---------------- 权限 ---------------- */

export type PermissionLevel = 'superuser' | 'bot_admin' | 'owner' | 'admin' | 'member' | 'all'
export type PermissionScene = 'all' | 'group' | 'private'

export interface PermissionAccountList {
  users: string[]
  groups: string[]
}

export interface PermissionLayer {
  enabled: boolean
  scene: PermissionScene
  level: PermissionLevel
  whitelist?: PermissionAccountList
  blacklist?: PermissionAccountList
  /** 命令条目可携带额外的 Bot 管理员名单，原样保留。 */
  bot_admins?: string[]
  [key: string]: unknown
}

export interface PermissionPlugin {
  top: PermissionLayer
  commands: Record<string, PermissionLayer>
}

export interface PermissionConfig {
  top: PermissionLayer
  sub_plugins: Record<string, PermissionPlugin>
  bot_admins?: string[]
  [key: string]: unknown
}

export const permissionsApi = {
  get: (options?: RequestOptions) => api.get<PermissionConfig>('/permissions', options),
  save: (config: PermissionConfig) => api.put<{ success: true }>('/permissions', config),
}

/* ---------------- 插件 / 命令元数据 ---------------- */

export interface PluginDetails {
  name: string
  description?: string
  usage?: string
  type?: string
  homepage?: string
}

export const metaApi = {
  plugins: (options?: RequestOptions) => api.get<Record<string, string>>('/plugins', options),
  details: (options?: RequestOptions) => api.get<Record<string, PluginDetails>>('/plugins/details', options),
  commands: (options?: RequestOptions) =>
    api.get<Record<string, Record<string, string>>>('/commands', options),
}

/* ---------------- 日志 ---------------- */

export type LogLevelName =
  | 'TRACE'
  | 'DEBUG'
  | 'INFO'
  | 'SUCCESS'
  | 'WARNING'
  | 'ERROR'
  | 'CRITICAL'

export interface LogStreamEntry {
  boot: string
  seq: number
  time: string
  ts?: string
  ts_ms?: number
  level: string
  name: string
  text: string
}

export interface LogHistoryItem {
  id: number
  ts: string
  ts_ms: number
  boot: string
  level: string
  name: string
  text: string
}

export interface LogHistory {
  items: LogHistoryItem[]
  total: number
  page: number
  page_size: number
}

export interface LogHistoryQuery {
  level?: string
  keyword?: string
  /** Unix 毫秒 */
  since?: number | null
  /** Unix 毫秒 */
  until?: number | null
  page?: number
  pageSize?: number
}

export const systemControlApi = {
  state: (options?: RequestOptions) => api.get<{ paused: boolean }>('/system/control', options),
  pause: () => api.post<{ paused: boolean }>('/system/pause'),
  resume: () => api.post<{ paused: boolean }>('/system/resume'),
  restart: () => api.post<{ ok: boolean; restarting: boolean }>('/system/restart'),
}

export const logsApi = {
  history: (query: LogHistoryQuery = {}, options?: RequestOptions) =>
    api.get<LogHistory>('/logs/history', {
      ...options,
      query: {
        level: query.level ?? 'INFO',
        keyword: query.keyword ?? '',
        since: query.since ?? undefined,
        until: query.until ?? undefined,
        page: query.page ?? 1,
        page_size: query.pageSize ?? 50,
      },
    }),
  clearHistory: () => api.delete<{ success: boolean }>('/logs/history'),
  getLevel: (options?: RequestOptions) => api.get<{ level: string }>('/logs/level', options),
  setLevel: (level: string) => api.put<{ level: string }>('/logs/level', { level }),
  streamUrl: () => sseUrl('/logs/stream'),
}
