import { api, streamNdjson, type RequestOptions } from './client'

/* ------------------------------------------------------------------ */
/* LocalChat                                                           */
/* ------------------------------------------------------------------ */

export interface LocalChatOptions {
  personas: string[]
  providers: string[]
}

export type LocalChatRole = 'user' | 'assistant'

export interface LocalChatMessage {
  id: string
  role: LocalChatRole
  content: string
  timestamp?: string
}

export interface LocalChatState {
  conversation: string
  tenant: string
  items: LocalChatMessage[]
  running: boolean
  message_id: string | null
  persona: string
  provider: string
  effective_persona: string
  can_chat: boolean
}

export type LocalChatEventType =
  | 'accepted'
  | 'message'
  | 'status'
  | 'error'
  | 'done'
  | 'heartbeat'

export interface LocalChatEvent {
  type: LocalChatEventType
  id?: string
  content?: string
}

export interface LocalChatSendPayload {
  text: string
  message_id: string
  nickname: string
  persona: string
  provider: string
}

const localChatPath = (conversation: string) =>
  `/local-chat/${encodeURIComponent(conversation)}`

export const localChatApi = {
  options: (options?: RequestOptions) =>
    api.get<LocalChatOptions>('/local-chat/options', options),

  history: (conversation: string, options?: RequestOptions) =>
    api.get<LocalChatState>(localChatPath(conversation), options),

  stop: (conversation: string, messageId: string) =>
    api.post<{ stopped: boolean }>(`${localChatPath(conversation)}/stop`, {
      message_id: messageId,
    }),

  clear: (conversation: string) =>
    api.delete<{ success: boolean; history_cleared: boolean }>(
      localChatPath(conversation),
    ),

  send: (
    conversation: string,
    payload: LocalChatSendPayload,
    onEvent: (event: LocalChatEvent) => void,
    signal: AbortSignal,
  ) =>
    streamNdjson<LocalChatEvent>(
      `${localChatPath(conversation)}/messages`,
      payload,
      onEvent,
      signal,
    ),
}

/* ------------------------------------------------------------------ */
/* 会员                                                                */
/* ------------------------------------------------------------------ */

export interface MembershipGroup {
  id: number
  group_id: string
  /** `GET /membership/groups|data` 返回该字段，`PUT/扩展` 返回模型字段。 */
  expiry?: string
  expires_at?: string | null
  status: string
  managed_by_bot?: string | null
  remark?: string | null
  last_reminder_on?: string | null
  expired_at?: string | null
  created_at?: string
  updated_at?: string
}

export interface MembershipCode {
  code: string
  length: number
  unit: string
  max_use: number
  used_count: number
  generated_time: string
  expire_at: string | null
  status: string
}

export interface MembershipGroupUpsertPayload {
  expires_at: string | null
  status: string
  managed_by_bot: string | null
  remark: string | null
}

export interface MembershipConsoleExtendPayload {
  group_id: string
  length: number
  unit: string
  renewer?: string
}

export interface MembershipGroupExtendPayload {
  duration_value: number
  duration_unit: string
  operator_user_id?: string
}

export interface MembershipGeneratePayload {
  length: number
  unit: string
  max_use: number
  expire_days?: number
}

export interface MembershipNotifyItem {
  group_id: string
  success: boolean
  error: string | null
  status: 'pending' | 'sending' | 'succeeded' | 'failed' | 'unknown'
}

export interface MembershipNotifyResult {
  task_id: string
  status: 'running' | 'completed'
  sent: number
  failed: number
  unknown: number
  items: MembershipNotifyItem[]
}

export interface MembershipJobResult {
  expired: number
  left: number
}

export const membershipApi = {
  groups: (options?: RequestOptions) =>
    api.get<MembershipGroup[]>('/membership/groups', options),

  data: (options?: RequestOptions) =>
    api.get<Record<string, MembershipGroup>>('/membership/data', options),

  codes: (options?: RequestOptions) =>
    api.get<Record<string, MembershipCode>>('/membership/codes', options),

  upsert: (groupId: string, payload: MembershipGroupUpsertPayload) =>
    api.put<MembershipGroup>(
      `/membership/groups/${encodeURIComponent(groupId)}`,
      payload,
    ),

  /** 控制台按时长续费；群记录不存在时由服务端创建。 */
  extend: (payload: MembershipConsoleExtendPayload) =>
    api.post<{ group_id: string; expiry: string; id?: number }>(
      '/membership/extend',
      payload,
    ),

  /** 指定群快速续费（只增加时长，不改备注等字段）。 */
  extendGroup: (groupId: string, payload: MembershipGroupExtendPayload) =>
    api.post<MembershipGroup>(
      `/membership/groups/${encodeURIComponent(groupId)}/extend`,
      payload,
    ),

  generateCode: (payload: MembershipGeneratePayload) =>
    api.post<{ code: string }>('/membership/generate', payload),

  remind: (groupId: string) =>
    api.post<{ sent: number }>('/membership/remind', { group_id: groupId }),

  notify: (payload: {
    request_id: string
    group_ids: string[]
    text: string
    images?: string[]
  }) => api.post<MembershipNotifyResult>('/membership/notify', payload),
  notifyTask: (taskId: string) => api.get<MembershipNotifyResult>(`/membership/notify/${encodeURIComponent(taskId)}`),

  leave: (groupId: string) =>
    api.post<{ left: number }>('/membership/leave', { group_id: groupId }),

  remove: (groupId: string) =>
    api.delete<{ deleted: number }>(
      `/membership/groups/${encodeURIComponent(groupId)}`,
    ),

  runJob: () => api.post<MembershipJobResult>('/membership/job/run'),
}

/* ------------------------------------------------------------------ */
/* 页面辅助                                                            */
/* ------------------------------------------------------------------ */

export interface AccountBot {
  /** 写入 `managed_by_bot` 的规范键（platform:bot_id）。 */
  key: string
  label: string
  platform: string
  bot_id: string
}

export interface MembershipSettings {
  expireNoticeDays: number
  renewalContact: string
}

const DEFAULT_MEMBERSHIP_SETTINGS: MembershipSettings = {
  expireNoticeDays: 7,
  renewalContact: '',
}

export const accountApi = {
  async bots(options?: RequestOptions): Promise<AccountBot[]> {
    const raw = await api.get<{
      bots?: Array<{ self_id?: string; adapter?: string } | string>
    }>('/bots', options)
    return (raw.bots ?? []).flatMap<AccountBot>((item) => {
      if (typeof item === 'string') {
        const botId = item.trim()
        return botId ? [{ key: botId, label: botId, platform: '', bot_id: botId }] : []
      }
      const botId = String(item?.self_id ?? '').trim()
      if (!botId) return []
      const platform = String(item?.adapter ?? '').trim()
      return [
        {
          key: platform ? `${platform}:${botId}` : botId,
          label: platform ? `${botId} · ${platform}` : botId,
          platform,
          bot_id: botId,
        },
      ]
    })
  },

  /** 读取会员提醒阈值；失败时页面沿用 7 天默认值。 */
  async membershipSettings(options?: RequestOptions): Promise<MembershipSettings> {
    const raw = await api.get<Record<string, unknown>>('/config', options)
    const system =
      raw.system && typeof raw.system === 'object' && !Array.isArray(raw.system)
        ? (raw.system as Record<string, unknown>)
        : null
    // 现有 /config 把会员配置放在 system.membership；兼容旧版平铺结构。
    const membership = system?.membership ?? raw.membership
    if (!membership || typeof membership !== 'object' || Array.isArray(membership)) {
      return { ...DEFAULT_MEMBERSHIP_SETTINGS }
    }
    const section = membership as Record<string, unknown>
    const days = Number(section.expire_notice_days)
    const contact = String(section.renewal_contact ?? '').trim()
    return {
      expireNoticeDays:
        Number.isFinite(days) && days >= 0
          ? Math.floor(days)
          : DEFAULT_MEMBERSHIP_SETTINGS.expireNoticeDays,
      renewalContact: contact,
    }
  },
}
