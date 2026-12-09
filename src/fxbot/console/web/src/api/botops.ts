// -*- coding: utf-8 -*-
import { api } from './index'
import { getToken } from './auth'

export interface BotOpsCapabilities {
  send: boolean
  list_groups: boolean
  leave: boolean
  manage: boolean
  whole_ban: boolean
  recall: boolean
}

export interface BotOpsBot {
  platform: string
  bot_id: string
  name?: string
  avatar: string
  capabilities: BotOpsCapabilities
}

export interface BotOpsGroup {
  group_id: string
  name: string
  last_seen: number
  pinned?: boolean
}

export interface BotOpsActivity {
  platform: string
  bot_id: string
  kind: 'group' | 'private'
  target_id: string
  activity_id: number
  last_seen: number
  name: string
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
  name?: string
  size?: number
  thumb?: string
  width?: number
  height?: number
}

export interface BotOpsMention {
  user_id: string
  name: string
}

export interface BotOpsMessage {
  id: number
  revision: number
  message_id: string | null
  user_id: string
  user_name: string
  text: string
  images: number
  recalled: number
  created_at: number
  direction: 'in' | 'out'
  can_recall: boolean
  media: BotOpsMedia[]
  mentions?: BotOpsMention[]
  reply?: { message_id: string; user_name?: string; index?: string; text?: string } | null
  forward?: boolean
  forward_id?: string
  chat_record?: boolean
  msg_idx?: string
  media_expired?: boolean
}

export interface BotOpsForwardNode {
  user_id?: string
  name?: string
  text?: string
  media?: { type: 'image' | 'video' | 'voice'; src: string }[]
  forwards?: string[]
}

export interface UploadedFile {
  data: string
  name: string
}

export interface SendPayload {
  platform: string
  bot_id: string
  target_type: 'group' | 'private'
  target_id: string
  text?: string
  images?: string[]
  videos?: UploadedFile[]
  voices?: UploadedFile[]
  mentions?: BotOpsMention[]
  reply_to?: string
}

export interface BotOpsPrivate {
  user_id: string
  name: string
  last_seen: number
  pinned?: boolean
}

export interface ActionPayload {
  platform: string
  bot_id: string
  action: 'leave' | 'ban' | 'kick' | 'whole_ban' | 'recall'
  target_type: 'group' | 'private'
  target_id: string
  user_id?: string
  duration?: number
  enabled?: boolean
  reject?: boolean
  message_id?: string
}

const query = (params: Record<string, string | number | undefined>) => {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== '') search.set(key, String(value))
  })
  return search.toString()
}

export const botOpsApi = {
  bots: (refresh = false) => api.get<{ bots: BotOpsBot[] }>(`/botops/bots?refresh=${Number(refresh)}`),
  groups: (platform: string, botId: string, refresh = false, signal?: AbortSignal) =>
    api.get<{ groups: BotOpsGroup[] }>(`/botops/groups?${query({ platform, bot_id: botId, refresh: Number(refresh) })}`, { signal }),
  privates: (platform: string, botId: string) =>
    api.get<{ privates: BotOpsPrivate[] }>(`/botops/privates?${query({ platform, bot_id: botId })}`),
  members: (platform: string, botId: string, groupId: string) =>
    api.get<{ members: BotOpsMember[] }>(
      `/botops/members?${query({ platform, bot_id: botId, group_id: groupId })}`,
    ),
  forward: (platform: string, botId: string, forwardId: string) =>
    api.get<{ nodes: BotOpsForwardNode[] }>(
      `/botops/forward?${query({ platform, bot_id: botId, forward_id: forwardId })}`,
    ),
  messages: (
    platform: string,
    botId: string,
    targetId: string,
    kind: 'group' | 'private' = 'group',
    limit = 50,
    beforeId?: number,
    afterId?: number,
    signal?: AbortSignal,
  ) =>
    api.get<{ items: BotOpsMessage[]; next_before: number | null; has_more: boolean; cursor: number }>(
      `/botops/messages?${query({
        platform,
        bot_id: botId,
        group_id: targetId,
        kind,
        limit,
        before_id: beforeId,
        after_id: afterId,
      })}`, { signal },
    ),
  changes: (platform: string, botId: string, targetId: string, kind: 'group' | 'private', cursor: number, signal?: AbortSignal) =>
    api.get<{ items: BotOpsMessage[]; cursor: number; has_more: boolean }>(
      `/botops/changes?${query({ platform, bot_id: botId, target_id: targetId, kind, cursor })}`, { signal },
    ),
  // 图片/视频要先上传到 QQ，可能超过全局 30 秒超时。
  send: (payload: SendPayload) =>
    api.post<{ ok: boolean; message_id: string }>('/botops/send', payload, { timeout: 180000 }),
  action: (payload: ActionPayload) => api.post<{ ok: boolean }>('/botops/action', payload),
  proxyUrl: (src: string, thumb = false) =>
    `/fxbot/botops/proxy?src=${encodeURIComponent(src)}&token=${encodeURIComponent(getToken())}${thumb ? '&thumb=1' : ''}`,
  pin: (payload: {
    platform: string
    bot_id: string
    target_type: 'group' | 'private'
    target_id: string
    pinned: boolean
  }) => api.post<{ ok: boolean; pinned: boolean }>('/botops/pin', payload),
  wsUrl: () => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${protocol}//${window.location.host}/fxbot/botops/ws?token=${encodeURIComponent(getToken())}`
  },
}
