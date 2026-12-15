import { api, sseUrl } from './client'

/* ------------------------------------------------------------------ */
/* 聊天学习：群风格 / 黑话 / 表达 / 表情                                  */
/* ------------------------------------------------------------------ */

export interface ChatTenant {
  tenant: string
  messages: number
  learn_count?: number
  use_count?: number
}

export interface ChatStyleExample {
  text: string
  seq?: number
}

export interface ChatStyle {
  tenant: string
  summary: string
  manual_override: string
  rules: string[]
  examples: ChatStyleExample[]
  version: number
  learn_count: number
  use_count: number
  evidence_seq_start: number
  evidence_seq_end: number
  evidence_count: number
  last_used_at: string | null
  updated_at: string | null
}

export interface ChatJargon {
  id: number
  term: string
  meaning: string
  status: string
  count: number
  learn_count: number
  use_count: number
  first_seen: string | null
  last_seen: string | null
  last_used_at: string | null
}

export interface ChatExpression {
  id: number
  situation: string
  style: string
  type: string
  count: number
  checked: boolean
  manual_checked: boolean
  rejected: boolean
  learn_count: number
  use_count: number
  source_message_seq: number
  last_used_at: string | null
  updated_at: string | null
}

export interface ChatExpressionCandidate {
  situation: string
  style: string
  evidence: string
}

export type ChatEmojiStatus = 'registered' | 'pending' | 'unidentified' | 'disabled'

export interface ChatEmoji {
  hash: string
  format: string
  description: string
  tags: string[]
  count: number
  last_used: string | null
  enabled: boolean
  registered: boolean
  vlm_processed: boolean
  status: ChatEmojiStatus | string
  register_time: string | null
  created_at: string | null
}

export interface ChatEmojiCounts {
  registered: number
  pending: number
  unidentified: number
  disabled: number
  all: number
}

export interface LearningListQuery {
  status?: string
  search?: string
  limit?: number
  offset?: number
}

export interface EmojiListQuery extends LearningListQuery {
  format?: string
  sort?: string
  order?: string
}

export interface LearningPage<T> {
  items: T[]
  total: number
}

export interface EmojiPage extends LearningPage<ChatEmoji> {
  counts: ChatEmojiCounts
}

export interface EmojiPatch {
  enabled?: boolean
  registered?: boolean
  description?: string
  tags?: string[]
}

function learningTenants(): Promise<ChatTenant[]> {
  return api
    .get<{ tenants: ChatTenant[] }>('/chat/tenants')
    .then((response) => (Array.isArray(response.tenants) ? response.tenants : []))
}

export const learningApi = {
  tenants: learningTenants,

  getStyle: (tenant: string) =>
    api.get<{ style: ChatStyle | null }>('/chat/style', { query: { tenant } }),
  saveStyle: (tenant: string, manualOverride: string) =>
    api.put<{ style: ChatStyle }>('/chat/style', { tenant, manual_override: manualOverride }),
  deleteStyle: (tenant: string) =>
    api.delete<{ deleted: boolean }>('/chat/style', { query: { tenant } }),

  async listJargon(tenant: string, query: LearningListQuery = {}): Promise<LearningPage<ChatJargon>> {
    const response = await api.get<LearningPage<ChatJargon>>('/chat/jargon', {
      query: {
        tenant,
        status: query.status ?? 'all',
        search: query.search ?? '',
        limit: query.limit ?? 20,
        offset: query.offset ?? 0,
      },
    })
    return { items: Array.isArray(response.items) ? response.items : [], total: Number(response.total) || 0 }
  },
  createJargon: (tenant: string, term: string, meaning: string) =>
    api.post<{ item: ChatJargon }>('/chat/jargon', { tenant, term, meaning }),
  deleteJargon: (tenant: string, id: number) =>
    api.delete<{ deleted: boolean }>(`/chat/jargon/${id}`, { query: { tenant } }),

  async listExpressions(
    tenant: string,
    query: LearningListQuery = {},
  ): Promise<LearningPage<ChatExpression>> {
    const response = await api.get<LearningPage<ChatExpression>>('/chat/expression', {
      query: {
        tenant,
        status: query.status ?? 'all',
        search: query.search ?? '',
        limit: query.limit ?? 20,
        offset: query.offset ?? 0,
      },
    })
    return { items: Array.isArray(response.items) ? response.items : [], total: Number(response.total) || 0 }
  },
  createExpression: (tenant: string, situation: string, style: string) =>
    api.post<{ item: ChatExpression }>('/chat/expression', { tenant, situation, style }),
  reviewExpression: (tenant: string, id: number, rejected: boolean) =>
    api.patch<{ rejected: boolean }>(`/chat/expression/${id}`, undefined, {
      query: { tenant, rejected },
    }),
  deleteExpression: (tenant: string, id: number) =>
    api.delete<{ deleted: boolean }>(`/chat/expression/${id}`, { query: { tenant } }),
  prepareExpressionLearning: (text: string) =>
    api.post<{ chunks: string[] }>('/chat/expression/learn/prepare', { text }),
  extractExpressionLearning: (tenant: string, text: string) =>
    api.post<{ candidates: ChatExpressionCandidate[] }>(
      '/chat/expression/learn/extract',
      { tenant, text },
      { timeoutMs: 120000 },
    ),
  importExpressions: (tenant: string, items: Array<{ situation: string; style: string }>) =>
    api.post<{ imported: number; items: ChatExpression[] }>('/chat/expression/import', { tenant, items }),

  async listEmoji(tenant: string, query: EmojiListQuery = {}): Promise<EmojiPage> {
    const response = await api.get<EmojiPage>('/chat/emoji', {
      query: {
        tenant,
        status: query.status ?? '',
        search: query.search ?? '',
        format: query.format ?? '',
        sort: query.sort ?? 'created_at',
        order: query.order ?? 'desc',
        limit: query.limit ?? 24,
        offset: query.offset ?? 0,
      },
    })
    return {
      items: Array.isArray(response.items) ? response.items : [],
      total: Number(response.total) || 0,
      counts: response.counts ?? {
        registered: 0,
        pending: 0,
        unidentified: 0,
        disabled: 0,
        all: 0,
      },
    }
  },
  uploadEmoji: (tenant: string, content: string, description = '', tags: string[] = []) =>
    api.post<{ item: ChatEmoji; warning?: string }>('/chat/emoji', { tenant, content, description, tags }),
  updateEmoji: (tenant: string, hash: string, patch: EmojiPatch) =>
    api.patch<{ item: ChatEmoji }>(`/chat/emoji/${encodeURIComponent(hash)}`, patch, {
      query: { tenant },
    }),
  deleteEmoji: (tenant: string, hash: string) =>
    api.delete<{ deleted: boolean }>(`/chat/emoji/${encodeURIComponent(hash)}`, {
      query: { tenant },
    }),
  batchDeleteEmoji: (tenant: string, hashes: string[]) =>
    api.post<{ deleted: number }>('/chat/emoji/batch-delete', { tenant, hashes }),
  emojiThumbnailUrl: (tenant: string, hash: string) =>
    mediaUrl(`/chat/emoji/${encodeURIComponent(hash)}/thumbnail`, { tenant }),
  emojiImageUrl: (tenant: string, hash: string) =>
    mediaUrl(`/chat/emoji/${encodeURIComponent(hash)}/image`, { tenant }),
}

/* ------------------------------------------------------------------ */
/* A_Memorix 长期记忆                                                   */
/* ------------------------------------------------------------------ */

export type AmemorixRecordType = 'paragraph' | 'entity' | 'relation' | 'episode' | 'fact'

export interface AmemorixRecord {
  type: AmemorixRecordType
  id: string
  title: string
  summary: string
  source: string
  source_label: string
  status: string
  created_at: string | null
  updated_at: string | null
  metadata: Record<string, unknown>
}

export interface AmemorixRecords {
  success: boolean
  query: string
  types: AmemorixRecordType[]
  include_inactive: boolean
  limit: number
  count: number
  counts: Record<string, number>
  items: AmemorixRecord[]
}

export interface AmemorixParagraph {
  hash: string
  content: string
  source: string
  created_at: string | null
}

export interface AmemorixRecordDetail {
  success: boolean
  record: AmemorixRecord
  detail: Record<string, unknown>
  paragraphs: AmemorixParagraph[]
}

export interface AmemorixStatus {
  available: boolean
  enabled: boolean
  error: string
  counts: {
    paragraphs: number
    entities: number
    relations: number
    episodes: number
    facts: number
    persons: number
    profiles: number
  }
  runtime: Record<string, unknown>
  integration: Record<string, boolean>
}

export interface AmemorixSource {
  source: string
  source_label: string
  count: number
  last_updated: string | null
}

export interface AmemorixProfile {
  person_id: string
  name: string
  user_id: string
  platform: string
  profile_text: string
  profile_version: number
  updated_at: string | null
  expires_at: string | null
  source_note: string
  fact_count: number
}

export interface AmemorixProfileDetail {
  person: Record<string, unknown>
  profile: {
    profile_version: number
    profile_text: string
    updated_at: string | null
    expires_at: string | null
    source_note: string
    aliases: string[]
    alias_override: boolean
  }
  facts: AmemorixRecord[]
}

export interface AmemorixGraphNode {
  id: string
  name: string
  hash: string
  appearance_count: number
}

export interface AmemorixGraphEdge {
  source: string
  target: string
  predicates: string[]
  relation_hashes: string[]
  confidence: number
  label: string
  relation_count: number
}

export interface AmemorixGraph {
  nodes: AmemorixGraphNode[]
  edges: AmemorixGraphEdge[]
  total_nodes: number
  total_edges: number
}

export interface AmemorixGraphNodeDetail {
  node: Record<string, unknown>
  relations: Array<Record<string, unknown>>
  paragraphs: AmemorixParagraph[]
}

export interface AmemorixRuntime {
  available: boolean
  error?: string
  [key: string]: unknown
}

export interface AmemorixTimelineItem {
  id: string
  category: string
  event_type: string
  title: string
  summary: string
  timestamp: string | null
  target: { type: string; id: string }
}

export interface AmemorixRecycleItem {
  id: string
  kind: 'operation' | 'fact'
  mode: string
  title: string
  summary: string
  count: number
  status: string
  created_at: string | null
  restored_at: string | null
  preview: Array<{ type: string; label: string }>
}

export interface AmemorixCorrectionItem {
  id: string
  kind: 'feedback' | 'plan'
  title: string
  status: string
  decision: string
  rollback_status: string
  created_at: string | null
  updated_at: string | null
  detail: Record<string, unknown>
}

export interface AmemorixCorrectionTarget {
  type: 'paragraph' | 'relation'
  id: string
}

export interface AmemorixCorrectionOperation {
  action: string
  target_type?: string
  hash?: string
  text?: string
  reason?: string
  [key: string]: unknown
}

export interface AmemorixCorrectionPreview {
  success: boolean
  plan_id: string
  plan: Record<string, unknown>
  preview: {
    request_text: string
    scope: string
    candidates: Array<Record<string, unknown>>
    operations: AmemorixCorrectionOperation[]
    cascade_preview?: Record<string, unknown>
    reason?: string
    [key: string]: unknown
  }
  requires_confirmation?: boolean
}

export interface AmemorixBundle {
  installation_id: string
  package_id: string
  version: string
  name: string
  /** 列表接口只返回 knowledge_packages 列，description/author 可能缺失。 */
  description?: string
  author?: string
  scope_type: string
  /** 全局安装时为空或 null。 */
  chat_id?: string | null
  status: string
  paragraph_count: number
  images: Record<string, unknown>
  installed_at?: string | null
  updated_at: string | null
  [key: string]: unknown
}

export interface AmemorixExportResult {
  success: boolean
  file_name?: string
  path?: string
  counts?: Record<string, number>
  size?: number
  manifest?: Record<string, unknown>
  [key: string]: unknown
}

export interface AmemorixImportTask {
  task_id: string
  source: string
  status: string
  current_step: string
  files?: Array<Record<string, unknown>>
  [key: string]: unknown
}

export interface AmemorixImportSettings {
  max_files_per_task: number
  max_file_size_mb: number
  max_paste_chars: number
  [key: string]: unknown
}

export interface AmemorixImage {
  asset_id: string
  occurrence_id: string
  content_hash: string
  mime_type: string
  byte_size: number
  width: number
  height: number
  status: string
  occurrence_count: number
  latest_occurrence_at: number | null
}

export interface AmemorixImageOccurrence {
  occurrence_id: string
  asset_id: string
  external_ref: string
  source_kind: string
  scope_type: string
  chat_id: string
  chat_name?: string
  message_id: string
  component_path: string
  occurred_at: number | null
  status: string
  created_at: number
}

export interface AmemorixImageObservation {
  observation_id: string
  occurrence_id: string
  text: string
  source_kind: string
  confirm_status: string
  version: number
  created_at: number
}

export interface AmemorixImageLink {
  link_id: string
  occurrence_id: string
  target_type: string
  target_id: string
  link_kind: string
  memory: { target_type: string; target_id: string; content: string } | null
}

export interface AmemorixImageDetail {
  success: boolean
  asset: {
    asset_id: string
    content_hash: string
    storage_key: string
    mime_type: string
    byte_size: number
    width: number
    height: number
    status: string
    created_at: number
    updated_at: number
  }
  occurrences: AmemorixImageOccurrence[]
  observations: AmemorixImageObservation[]
  links: AmemorixImageLink[]
}

export interface AmemorixImageStatus {
  status: string
  message?: string
  dimension?: number
  stats?: Record<string, number>
  recovery?: Record<string, unknown>
  index_progress?: Record<string, unknown>
  [key: string]: unknown
}

export interface AmemorixImagesResult {
  success: boolean
  items: AmemorixImage[]
  status?: string
  error?: string
}

export interface AmemorixRecordQuery {
  query?: string
  types?: string
  limit?: number
  includeInactive?: boolean
}

export interface AmemorixImportBundlePayload {
  file_name: string
  content_base64: string
  tenant?: string
  mode?: string
}

export interface AmemorixPasteImportPayload {
  tenant: string
  name?: string
  content: string
  input_mode?: string
  llm_enabled?: boolean
}

export interface AmemorixUploadImportPayload {
  tenant: string
  file_name: string
  content_base64: string
  input_mode?: string
  llm_enabled?: boolean
}

function mediaUrl(path: string, query: Record<string, string>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== '') params.set(key, value)
  }
  const suffix = params.toString()
  return sseUrl(suffix ? `${path}?${suffix}` : path)
}

export const amemorixApi = {
  status: (tenant: string) => api.get<AmemorixStatus>('/amemorix/status', { query: { tenant } }),

  records: (tenant: string, query: AmemorixRecordQuery = {}) =>
    api.get<AmemorixRecords>('/amemorix/records', {
      query: {
        tenant,
        query: query.query ?? '',
        types: query.types ?? '',
        limit: query.limit ?? 80,
        include_inactive: query.includeInactive ? 'true' : 'false',
      },
    }),
  record: (tenant: string, type: string, id: string) =>
    api.get<AmemorixRecordDetail>(
      `/amemorix/records/${encodeURIComponent(type)}/${encodeURIComponent(id)}`,
      { query: { tenant } },
    ),
  deleteRecord: (tenant: string, type: string, id: string) =>
    api.delete<{ deleted: boolean }>(
      `/amemorix/records/${encodeURIComponent(type)}/${encodeURIComponent(id)}`,
      { query: { tenant } },
    ),
  sources: (tenant: string) =>
    api.get<{ items: AmemorixSource[] }>('/amemorix/sources', { query: { tenant } }),

  episodes: (tenant: string, query = '', limit = 100) =>
    api.get<{ items: AmemorixRecord[] }>('/amemorix/episodes', {
      query: { tenant, query, limit },
    }),
  profiles: (tenant: string, query = '', limit = 100) =>
    api.get<{ items: AmemorixProfile[] }>('/amemorix/profiles', {
      query: { tenant, query, limit },
    }),
  profile: (tenant: string, personId: string) =>
    api.get<AmemorixProfileDetail>(`/amemorix/profiles/${encodeURIComponent(personId)}`, {
      query: { tenant },
    }),
  graph: (tenant: string, limit = 200) =>
    api.get<AmemorixGraph>('/amemorix/graph', { query: { tenant, limit } }),
  graphNode: (tenant: string, node: string) =>
    api.get<AmemorixGraphNodeDetail>('/amemorix/graph/node', { query: { tenant, node } }),
  timeline: (tenant: string, limit = 100) =>
    api.get<{ items: AmemorixTimelineItem[] }>('/amemorix/timeline', {
      query: { tenant, limit },
    }),

  recycle: (tenant: string, limit = 50) =>
    api.get<{ items: AmemorixRecycleItem[] }>('/amemorix/recycle', {
      query: { tenant, limit },
    }),
  restoreRecycle: (tenant: string, kind: string, id: string) =>
    api.post<{ success: boolean }>('/amemorix/recycle/restore', { tenant, kind, id }),
  purgeRecycle: (tenant: string, graceHours = 24) =>
    api.post<{ success: boolean; result: Record<string, unknown> }>('/amemorix/recycle/purge', {
      tenant,
      grace_hours: graceHours,
    }),

  corrections: (tenant: string, kind = '', limit = 50) =>
    api.get<{ items: AmemorixCorrectionItem[] }>('/amemorix/corrections', {
      query: { tenant, kind, limit },
    }),
  previewCorrection: (payload: {
    tenant: string
    request_text: string
    targets: AmemorixCorrectionTarget[]
  }) => api.post<AmemorixCorrectionPreview>('/amemorix/corrections/preview', payload),
  executeCorrection: (tenant: string, planId: string) =>
    api.post<{ success: boolean; plan_id?: string }>('/amemorix/corrections/execute', {
      tenant,
      plan_id: planId,
    }),
  rollbackCorrection: (tenant: string, kind: string, id: string) =>
    api.post<{ success: boolean }>('/amemorix/corrections/rollback', { tenant, kind, id }),

  bundles: (limit = 50) => api.get<{ items: AmemorixBundle[] }>('/amemorix/bundles', { query: { limit } }),
  inspectBundle: (path: string) =>
    api.get<Record<string, unknown>>('/amemorix/bundles/inspect', { query: { path } }),
  exportBundle: (tenant = '', contentLevel = 'knowledge') =>
    api.post<AmemorixExportResult>('/amemorix/bundles/export', {
      tenant,
      content_level: contentLevel,
    }),
  importBundle: (payload: AmemorixImportBundlePayload) =>
    api.post<Record<string, unknown>>('/amemorix/bundles/import', payload),
  uninstallBundle: (installationId: string) =>
    api.post<Record<string, unknown>>('/amemorix/bundles/uninstall', {
      installation_id: installationId,
    }),
  bundleFileUrl: (fileName: string) =>
    mediaUrl('/amemorix/bundles/file', { file_name: fileName }),

  imports: (limit = 50) =>
    api.get<{ items: AmemorixImportTask[]; settings: AmemorixImportSettings }>('/amemorix/imports', {
      query: { limit },
    }),
  importSettings: () =>
    api.get<{ success: boolean; settings: AmemorixImportSettings }>('/amemorix/imports/settings'),
  importTask: (taskId: string) =>
    api.get<{ success: boolean; task: AmemorixImportTask }>(
      `/amemorix/imports/${encodeURIComponent(taskId)}`,
      { query: { chunks: 'true' } },
    ),
  pasteImport: (payload: AmemorixPasteImportPayload) =>
    api.post<Record<string, unknown>>('/amemorix/imports/paste', payload),
  uploadImport: (payload: AmemorixUploadImportPayload) =>
    api.post<Record<string, unknown>>('/amemorix/imports/upload', payload),
  cancelImport: (taskId: string) =>
    api.post<Record<string, unknown>>(`/amemorix/imports/${encodeURIComponent(taskId)}/cancel`),
  retryImport: (taskId: string) =>
    api.post<Record<string, unknown>>(`/amemorix/imports/${encodeURIComponent(taskId)}/retry`),

  images: (tenant: string, limit = 24, offset = 0) =>
    api.get<AmemorixImagesResult>('/amemorix/images', {
      query: { tenant, limit, offset },
    }),
  imageStatus: () => api.get<AmemorixImageStatus>('/amemorix/images/status'),
  retryImages: () =>
    api.post<{ success: boolean; count?: number; counts?: Record<string, number> }>(
      '/amemorix/images/retry',
    ),
  uploadImage: (tenant: string, contentBase64: string, description = '') =>
    api.post<Record<string, unknown>>('/amemorix/images', {
      tenant,
      content_base64: contentBase64,
      description,
    }),
  imageDetail: (tenant: string, assetId: string) =>
    api.get<AmemorixImageDetail>(
      `/amemorix/images/${encodeURIComponent(assetId)}/detail`,
      { query: { tenant } },
    ),
  deleteImage: (tenant: string, occurrenceId: string) =>
    api.delete<Record<string, unknown>>(
      `/amemorix/images/${encodeURIComponent(occurrenceId)}`,
      { query: { tenant } },
    ),
  imageUrl: (tenant: string, occurrenceId: string) =>
    mediaUrl(`/amemorix/images/${encodeURIComponent(occurrenceId)}/file`, { tenant }),

  runtime: () => api.get<AmemorixRuntime>('/amemorix/runtime'),
  selfCheck: () =>
    api.post<{ success: boolean; report: Record<string, unknown> }>(
      '/amemorix/runtime/self-check',
    ),
}
