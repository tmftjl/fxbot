import { api, wsUrl, type RequestOptions } from './client'

export type BotOpsKind = 'group' | 'private'
export type BotOpsKindFilter = BotOpsKind | 'all'

export interface BotOpsCapabilities {
  send: boolean
  file: boolean
  list_groups: boolean
  leave: boolean
  manage: boolean
  whole_ban: boolean
  recall: boolean
}

export interface BotOpsBot {
  platform: string
  bot_id: string
  name: string
  avatar: string
  capabilities: BotOpsCapabilities
}

export interface BotOpsSession {
  key: string
  platform: string
  bot_id: string
  kind: BotOpsKind
  target_id: string
  name: string
  avatar: string
  pinned: boolean
  note?: string
  last_time: number
  last_preview: string
  message_count: number
}

export interface BotOpsMember {
  user_id: string
  nickname: string
  card: string
  role: string
}

export interface BotOpsMedia {
  type: 'image' | 'video' | 'voice' | 'file'
  src: string
  url?: string
  name?: string
  size?: number
  thumb?: string
  width?: number
  height?: number
}

export type MsgSeg =
  | { type: 'text'; text: string }
  | { type: 'markdown'; content: string; template?: unknown }
  | { type: 'card'; content: { title?: string; description?: string; pic_url?: string; url?: string } }
  | { type: 'mention'; user_id: string; name: string }
  | { type: 'reply'; message_id?: string; text?: string; user_name?: string; timestamp?: number; segments?: MsgSeg[] }
  | { type: 'image'; src: string; url?: string; thumb?: string; width?: number; height?: number; expired?: boolean }
  | { type: 'video'; src: string; url?: string; name?: string; size?: number }
  | { type: 'voice'; src: string; url?: string; name?: string; size?: number }
  | { type: 'file'; src: string; url?: string; name?: string; size?: number }
  | { type: 'face'; text: string }
  | { type: 'forward'; id?: string; count?: number; items?: MsgSeg[][]; authors?: string[]; user_ids?: string[]; avatars?: string[]; expired?: boolean }
  | { type: 'button'; content?: Record<string, unknown>; raw?: unknown; expired?: boolean }
  | { type: 'ark'; content?: Record<string, unknown>; expired?: boolean }
  | { type: 'unknown'; kind?: string; text?: string; raw?: unknown }

export interface BotOpsSender {
  id: string
  name: string
  avatar?: string
  role?: string
}

export interface BotOpsReply {
  timestamp?: number
  message_id?: string
  msg_idx?: string
  text?: string
  user_name?: string
  segments?: MsgSeg[]
}

export interface BotOpsMessage {
  id: number
  revision: number
  platform?: string
  bot_id?: string
  session_key?: string
  message_id: string | null
  msg_idx?: string
  direction: 'in' | 'out'
  /** 保存接收时可获得的发送者信息；旧历史可能只有扁平字段。 */
  sender?: BotOpsSender
  user_id?: string
  user_name?: string
  timestamp?: number
  created_at?: number
  segments: MsgSeg[]
  reply?: BotOpsReply | null
  mentions?: Array<{ user_id: string; name: string }>
  recalled: boolean | number
  can_recall: boolean
  forward: boolean | number
  forward_id?: string
  chat_record: boolean | number
  media_expired?: boolean
  media: BotOpsMedia[]
  text?: string
  /** 暂未建模的扩展字段，查看原始消息时原样展示。 */
  [key: string]: unknown
}

export interface BotOpsForwardNode {
  segments?: MsgSeg[]
  user_id?: string
  name?: string
  text?: string
  media?: Array<{ type?: string; src: string }>
  forwards?: string[]
  [key: string]: unknown
}

export interface SessionsResponse {
  items: BotOpsSession[]
  total: number
  has_more: boolean
  next_cursor: string | null
}

export interface MessagesResponse {
  items: BotOpsMessage[]
  next_before: number | null
  has_more: boolean
  cursor: number
}

export interface LocateMessageResponse {
  found: boolean
  items: BotOpsMessage[]
  target_id: number | null
  next_before: number | null
  has_more: boolean
  cursor: number
}

export interface ChangesResponse {
  items: BotOpsMessage[]
  cursor: number
  has_more: boolean
}

export interface BotOpsActivity {
  platform: string
  bot_id: string
  kind: BotOpsKind
  target_id: string
  activity_id: number
  last_seen: number
  last_preview?: string
  name?: string
}

export interface UploadedFile {
  data: string
  name: string
}

export interface SendTarget {
  platform: string
  bot_id: string
  target_type: BotOpsKind
  target_id: string
}

export interface SendPayload extends SendTarget {
  mode?: 'plain' | 'markdown' | 'card' | 'rich'
  markdown?: string
  card?: { type: 'tuwen'; content: Record<string, string> }
  text?: string
  images?: string[]
  videos?: UploadedFile[]
  voices?: UploadedFile[]
  mentions?: Array<{ user_id: string; name: string }>
  reply_to?: string
  files?: UploadedFile[]
}

export interface BotOpsActionPayload extends SendTarget {
  action: 'leave' | 'ban' | 'kick' | 'whole_ban' | 'recall'
  user_id?: string
  duration?: number
  enabled?: boolean
  reject?: boolean
  message_id?: string
}

export interface SessionQuery {
  platform: string
  bot_id: string
  kind: BotOpsKindFilter
  q?: string
  limit?: number
  cursor?: string | null
}

export interface MessageQuery {
  platform: string
  bot_id: string
  group_id: string
  kind: BotOpsKind
  limit?: number
  before_id?: number | null
  after_id?: number | null
}

export interface WsIdentity {
  platform: string
  bot_id: string
  kind: BotOpsKind
  target_id: string
  version: number
}

export type BotOpsWsFrame =
  | { type: 'ping' }
  | { type: 'pong' }
  | { type: 'unsubscribed' }
  | ({ type: 'subscribed' } & WsIdentity)
  | ({ type: 'resync' } & WsIdentity)
  | ({ type: 'batch'; data: BotOpsMessage[]; reset?: boolean } & WsIdentity)
  | { type: 'activity'; data: BotOpsActivity[] }
  | { type: 'error'; detail: string }

export const botOpsApi = {
  bots: (refresh = false, options?: RequestOptions) =>
    api.get<{ bots: BotOpsBot[] }>('/botops/bots', {
      ...options,
      query: { refresh: refresh ? 1 : 0 },
    }),

  sessions: (query: SessionQuery, options?: RequestOptions) =>
    api.get<SessionsResponse>('/botops/sessions', {
      ...options,
      query: {
        platform: query.platform,
        bot_id: query.bot_id,
        kind: query.kind,
        q: query.q,
        limit: query.limit ?? 30,
        cursor: query.cursor ?? undefined,
      },
    }),

  messages: (query: MessageQuery, options?: RequestOptions) =>
    api.get<MessagesResponse>('/botops/messages', {
      ...options,
      query: {
        platform: query.platform,
        bot_id: query.bot_id,
        group_id: query.group_id,
        kind: query.kind,
        limit: query.limit ?? 20,
        before_id: query.before_id ?? undefined,
        after_id: query.after_id ?? undefined,
      },
    }),

  locateMessage: (
    query: {
      platform: string
      bot_id: string
      group_id: string
      kind: BotOpsKind
      message_id?: string
      msg_idx?: string
      before?: number
      after?: number
    },
    options?: RequestOptions,
  ) =>
    api.get<LocateMessageResponse>('/botops/messages/locate', { ...options, query }),

  changes: (
    query: { platform: string; bot_id: string; target_id: string; kind: BotOpsKind; cursor: number },
    options?: RequestOptions,
  ) =>
    api.get<ChangesResponse>('/botops/changes', {
      ...options,
      query: {
        platform: query.platform,
        bot_id: query.bot_id,
        target_id: query.target_id,
        kind: query.kind,
        cursor: query.cursor,
      },
    }),

  members: (platform: string, botId: string, groupId: string, options?: RequestOptions) =>
    api.get<{ members: BotOpsMember[] }>('/botops/members', {
      ...options,
      query: { platform, bot_id: botId, group_id: groupId },
    }),

  forward: (platform: string, botId: string, forwardId: string, options?: RequestOptions) =>
    api.get<{ nodes: BotOpsForwardNode[] }>('/botops/forward', {
      ...options,
      query: { platform, bot_id: botId, forward_id: forwardId },
    }),

  // 上传媒体可能超过默认 30 秒超时。
  send: (payload: SendPayload) =>
    api.post<{ ok: boolean; message_id: string }>('/botops/send', payload, { timeoutMs: 180000 }),

  action: (payload: BotOpsActionPayload) =>
    api.post<{ ok: boolean }>('/botops/action', payload),

  pin: (payload: SendTarget & { pinned: boolean }) =>
    api.post<{ ok: boolean; pinned: boolean }>('/botops/pin', payload),

  wsUrl: () => wsUrl('/botops/ws'),
}
