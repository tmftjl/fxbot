import { ApiError, api } from './client'

/* ------------------------------------------------------------------ */
/* 通用响应                                                             */
/* ------------------------------------------------------------------ */

export interface ApiEnvelope<T> {
  success?: boolean
  message?: string
  data?: T
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function unwrapData<T>(response: T | ApiEnvelope<T>, errorMessage: string): T {
  if (isRecord(response) && 'data' in response) {
    const data = (response as ApiEnvelope<T>).data
    if (data === undefined) throw new ApiError(200, response, errorMessage)
    return data
  }
  return response as T
}

/* ------------------------------------------------------------------ */
/* Provider / 任务路由                                                  */
/* ------------------------------------------------------------------ */

export type ProviderCapability = 'chat' | 'embedding' | 'stt' | 'tts'

export interface ProviderTypeOption {
  type: string
  provider_type: ProviderCapability | string
  label: string
  default_base_url: string
  default_timeout: number
  default_embedding_dim: number | null
  default_embed_batch_limit: number | null
  default_voice: string | null
}

export interface ProviderItem {
  name: string
  vendor: string
  type: string
  type_label: string
  provider_type: ProviderCapability | string
  base_url: string
  model: string
  timeout: number
  embedding_dim: number | null
  embed_batch_limit: number | null
  voice: string | null
  has_api_key: boolean
  is_default: boolean
}

export interface VendorItem {
  name: string
  type: string
  type_label: string
  base_url: string
  has_api_key: boolean
  model_count: number
}

export interface VendorTypeOption {
  type: string
  label: string
  default_base_url: string
  default_timeout?: number
}

export interface ProviderListData {
  providers: ProviderItem[]
  vendors: VendorItem[]
  types: ProviderTypeOption[]
  vendor_types: VendorTypeOption[]
  default_provider: string
}

export interface VendorPayload {
  name?: string
  type: string
  base_url: string
  api_key?: string
}

export interface ModelPayload {
  name?: string
  vendor: string
  provider_type: string
  model: string
  timeout: number
  embedding_dim?: number | null
  embed_batch_limit?: number | null
  voice?: string | null
}

export interface ModelRoutingProvider {
  name: string
  vendor?: string
  model: string
  type_label: string
  provider_type: string
}

export interface ModelRoutingTask {
  task: string
  label: string
  description: string
  advanced: boolean
  provider: string
  provider_type: string
  model: string
  configured: boolean
}

export interface ModelRoutingWebService {
  name: string
  adapter: string
  timeout: number
  has_api_key: boolean
}

export interface ModelRoutingData {
  tasks: ModelRoutingTask[]
  providers: ModelRoutingProvider[]
  web_services: ModelRoutingWebService[]
  default_provider: string
}

export const aiProviderApi = {
  async list(): Promise<ProviderListData> {
    const response = await api.get<ApiEnvelope<ProviderListData> | ProviderListData>('/ai_chat/providers')
    const data = unwrapData(response, 'Provider 列表响应缺少数据')
    if (!data || !Array.isArray(data.providers)) {
      throw new ApiError(200, response, 'Provider 列表响应格式不正确')
    }
    return {
      providers: data.providers,
      vendors: Array.isArray(data.vendors) ? data.vendors : [],
      types: Array.isArray(data.types) ? data.types : [],
      vendor_types: Array.isArray(data.vendor_types) ? data.vendor_types : [],
      default_provider: typeof data.default_provider === 'string' ? data.default_provider : '',
    }
  },
  createVendor: (payload: VendorPayload) =>
    api.post<ApiEnvelope<unknown>>('/ai_chat/vendor', payload),
  updateVendor: (name: string, payload: VendorPayload) =>
    api.put<ApiEnvelope<unknown>>(`/ai_chat/vendor/${encodeURIComponent(name)}`, payload),
  removeVendor: (name: string) =>
    api.delete<ApiEnvelope<unknown>>(`/ai_chat/vendor/${encodeURIComponent(name)}`),
  createModel: (payload: ModelPayload) =>
    api.post<ApiEnvelope<unknown>>('/ai_chat/model', payload),
  updateModel: (name: string, payload: ModelPayload) =>
    api.put<ApiEnvelope<unknown>>(`/ai_chat/model/${encodeURIComponent(name)}`, payload),
  removeModel: (name: string) =>
    api.delete<ApiEnvelope<unknown>>(`/ai_chat/model/${encodeURIComponent(name)}`),
  setDefault: (name: string) =>
    api.post<ApiEnvelope<unknown>>(`/ai_chat/model/${encodeURIComponent(name)}/default`),
  async routing(): Promise<ModelRoutingData> {
    const response = await api.get<ApiEnvelope<ModelRoutingData> | ModelRoutingData>('/ai_chat/routing')
    const data = unwrapData(response, '任务路由响应缺少数据')
    if (!data || !Array.isArray(data.tasks)) {
      throw new ApiError(200, response, '任务路由响应格式不正确')
    }
    return {
      tasks: data.tasks,
      providers: Array.isArray(data.providers) ? data.providers : [],
      web_services: Array.isArray(data.web_services) ? data.web_services : [],
      default_provider: typeof data.default_provider === 'string' ? data.default_provider : '',
    }
  },
  setRouting: (task: string, provider: string) =>
    api.put<ApiEnvelope<unknown>>(`/ai_chat/routing/${encodeURIComponent(task)}`, { provider }),
}

/* ------------------------------------------------------------------ */
/* 人格与知识库                                                         */
/* ------------------------------------------------------------------ */

export interface PersonaListData {
  default: string
  items: Record<string, string>
}

export interface KnowledgeStats {
  persona_name: string
  count: number
}

export interface KnowledgeImportResult {
  success: boolean
  message: string
  count: number
}

export const aiPersonaApi = {
  getPersonas: (refresh = false) =>
    api.get<PersonaListData>(`/ai_chat/personas${refresh ? '?refresh=true' : ''}`),
  create: (key: string, desc: string) =>
    api.post<{ success: boolean; message?: string }>('/ai_chat/persona', { key, desc }),
  update: (key: string, desc: string) =>
    api.put<{ success: boolean; message?: string }>(`/ai_chat/persona/${encodeURIComponent(key)}`, { desc }),
  remove: (key: string) =>
    api.delete<{ success: boolean; message?: string }>(`/ai_chat/persona/${encodeURIComponent(key)}`),
  getKnowledgeStats: (persona: string) =>
    api.get<KnowledgeStats>(`/ai_chat/knowledge/${encodeURIComponent(persona)}/stats`),
  importKnowledgeText: (persona: string, text: string, source = 'webui_import') =>
    api.post<KnowledgeImportResult>(`/ai_chat/knowledge/${encodeURIComponent(persona)}/text`, { text, source }),
  clearKnowledge: (persona: string) =>
    api.delete<{ success: boolean; message: string }>(`/ai_chat/knowledge/${encodeURIComponent(persona)}`),
}

/* ------------------------------------------------------------------ */
/* 配置 schema 与控制台配置                                             */
/* ------------------------------------------------------------------ */

export interface ConfigSchemaOption {
  label: string
  value: string
}

export interface ConfigSchemaRules {
  pattern?: string
  message?: string
  required?: boolean
  min?: number
  max?: number
}

export interface ConfigSchemaItem {
  field?: string
  label: string
  component: string
  componentProps?: Record<string, unknown>
  default?: unknown
  helpMessage?: string
  bottomHelpMessage?: string
  required?: boolean
  rules?: ConfigSchemaRules[]
}

export interface ConfigCard {
  key: string
  title: string
  desc?: string
  category?: string
  schemas: ConfigSchemaItem[]
}

export interface ConfigTab {
  key: string
  title: string
  order?: number
  dataKey?: string
  cards: ConfigCard[]
}

export interface ConsoleConfigData {
  configs: Record<string, Record<string, unknown>>
  revisions: Record<string, string>
}

export const aiConfigApi = {
  getChatSchema: () => api.get<ConfigTab>('/config/chat'),
  async getConfig(): Promise<ConsoleConfigData> {
    const raw = await api.get<Record<string, unknown>>('/config')
    const revisions: Record<string, string> = {}
    if (isRecord(raw.revisions)) {
      for (const [key, value] of Object.entries(raw.revisions)) {
        if (typeof value === 'string') revisions[key] = value
      }
    }
    const configs: Record<string, Record<string, unknown>> = {}
    for (const [key, value] of Object.entries(raw)) {
      if (key !== 'revisions' && isRecord(value)) configs[key] = value
    }
    return { configs, revisions }
  },
  async saveSystemConfig(
    system: Record<string, unknown>,
    baseRevisions: Record<string, string>,
  ): Promise<Record<string, string>> {
    const response = await api.put<{ success?: boolean; revisions?: Record<string, string> }>('/config', {
      system,
      base_revisions: baseRevisions,
    })
    return isRecord(response.revisions) ? (response.revisions as Record<string, string>) : {}
  },
}

/** 配置掩码字符：全为掩码时表示未提交新密钥。 */
export function isMaskedSecret(value: unknown): boolean {
  if (typeof value !== 'string') return false
  const trimmed = value.trim()
  return trimmed.length > 0 && /^[*•·]+$/.test(trimmed)
}

/* ------------------------------------------------------------------ */
/* ChatReply / 会话与学习资产                                           */
/* ------------------------------------------------------------------ */

export interface ChatTenant {
  tenant: string
  messages: number
  learn_count?: number
  use_count?: number
}

export interface ChatSessionChoice {
  bound: string
  effective: string
  options: string[]
}

export interface ChatSessionSettings {
  tenant: string
  provider: ChatSessionChoice
  persona: ChatSessionChoice
  talk_value: {
    bound: number | null
    effective: number
  }
  proactive: {
    switch: boolean | null
  }
}

export interface ChatSessionSavePayload {
  tenant: string
  persona?: string | null
  provider?: string | null
  talk_value?: number | null
}

export interface ChatSessionSaveResult {
  settings: ChatSessionSettings
  history_cleared: boolean
}

export interface ChatRecentMessage {
  role: string
  content: string
  timestamp: string | null
  sender_id: string
  sender_name: string
  at_bot: boolean
  quote: string
}

export interface ChatSessionDigest {
  state: {
    generation: number
    cleared_at: string | null
    updated_at: string | null
    last_active_at: string | null
    learn_enabled: boolean | null
    proactive_enabled: boolean | null
  }
  style: {
    version: number
    summary: string
    rules: number
    examples: number
    learn_count: number
    use_count: number
    last_used_at: string | null
  } | null
  jargon: Record<string, number>
  expressions: { total: number; checked: number; rejected: number }
  emoji: { total: number; enabled: number }
  turns: Record<string, number>
  cursors: Record<
    string,
    {
      cursor_seq: number
      backlog: number
      fail_count: number
      next_retry_at: string | null
      last_error: string
    }
  >
}

export interface ChatPlannerSample {
  id: number
  turn_id: string
  trigger_kind: string
  action: string
  label: number
  features: Record<string, unknown>
  provider: string
  model: string
  created_at: string | null
}

export interface ChatReplyGateWindow {
  window_seconds: number
  scored_rounds: number
  expected_proactive: number
  expected_forced: number
  expected_replies: number
  actual_replies: number
}

export interface ChatReplyGateObservation {
  occurred_at: string
  probability: number
  threshold: number
  would_trigger: boolean
  expected_replies: number
  target_replies: number
  actual_replies: number
  keep_ratio: number
  features: Record<string, unknown>
}

export interface ChatReplyGateBucket {
  bucket: string
  count: number
}

export interface ChatReplyGateBackoff {
  pending: number
  delay_seconds: number
}

export interface ChatReplyGate {
  calibrated: boolean
  window: ChatReplyGateWindow
  backoff: ChatReplyGateBackoff
  observations: ChatReplyGateObservation[]
  distribution: ChatReplyGateBucket[]
  proactive: {
    talk_value: number
    switch: boolean | null
  }
}

export interface ChatTrace {
  id: number
  turn_id: string
  trigger_kind: string
  request_preview: string
  injected: Record<string, unknown>
  budget: Record<string, unknown>
  provider: string
  latency_ms: number
  error: string
  created_at: string | null
}

export interface ChatModelTrace {
  path: string
  category: string
  created_at: string
  size: number
  model_name: string
  provider: string
  turn_id: string
  task: string
  duration_ms: number
  status: string
  output_title: string
  reasoning_preview: string
  reply_preview: string
}

export interface ChatHealth {
  enabled: boolean
  storage_ready: boolean
  degraded_reason: string
  scheduler_ready: boolean
  online_bots: number
}

export const aiChatApi = {
  async tenants(): Promise<ChatTenant[]> {
    const response = await api.get<{ tenants: ChatTenant[] }>('/chat/tenants')
    return Array.isArray(response.tenants) ? response.tenants : []
  },
  getSession: (tenant: string) =>
    api.get<ChatSessionSettings>('/chat/session', { query: { tenant } }),
  saveSession: (payload: ChatSessionSavePayload) =>
    api.put<ChatSessionSaveResult>('/chat/session', payload),
  getSessionDigest: (tenant: string) =>
    api.get<{ digest: ChatSessionDigest }>('/chat/session/digest', { query: { tenant } }),
  listMessages: (tenant: string, limit = 40) =>
    api.get<{ items: ChatRecentMessage[] }>('/chat/messages', { query: { tenant, limit } }),
  async listPlannerSamples(tenant: string, limit = 100): Promise<ChatPlannerSample[]> {
    const response = await api.get<{ items: ChatPlannerSample[] }>('/chat/planner', { query: { tenant, limit } })
    return Array.isArray(response.items) ? response.items : []
  },
  getReplyGate: (tenant: string, limit = 100) =>
    api.get<ChatReplyGate>('/chat/gate', { query: { tenant, limit } }),
  async listTraces(tenant: string, limit = 100): Promise<ChatTrace[]> {
    const response = await api.get<{ items: ChatTrace[] }>('/chat/trace', { query: { tenant, limit } })
    return Array.isArray(response.items) ? response.items : []
  },
  async listModelTraces(tenant: string, limit = 100): Promise<ChatModelTrace[]> {
    const response = await api.get<{ items: ChatModelTrace[] }>('/chat/model_traces', { query: { tenant, limit } })
    return Array.isArray(response.items) ? response.items : []
  },
  getModelTrace: (path: string) =>
    api.get<{ snapshot: Record<string, unknown> }>('/chat/model_traces/detail', { query: { path } }),
  getHealth: () => api.get<ChatHealth>('/chat/health'),
}
