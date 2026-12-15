export type Direction = 'in' | 'out'
export type TargetKind = 'group' | 'private'

export interface MediaRef {
  type: 'image' | 'video' | 'voice' | 'file'
  src: string
  name?: string
  size?: number
  thumb?: string
  width?: number
  height?: number
}

export type MsgSeg =
  | { type: 'text'; text: string }
  | { type: 'markdown'; content: string }
  | { type: 'card'; content: { title?: string; description?: string; pic_url?: string; url?: string } }
  | { type: 'mention'; user_id: string; name: string }
  | { type: 'reply'; message_id?: string; text?: string; user_name?: string }
  | { type: 'image'; src: string; thumb?: string; width?: number; height?: number }
  | { type: 'video' | 'voice' | 'file'; src: string; name?: string; size?: number }
  | { type: 'face'; text: string }
  | { type: 'forward'; id?: string; count?: number }

export interface Session {
  key: string
  platform: string
  bot_id: string
  kind: TargetKind
  target_id: string
  name: string
  avatar: string
  pinned: boolean
  note?: string
  last_time: number
  last_preview: string
  message_count: number
}

export interface Message {
  id: number
  platform: string
  bot_id: string
  session_key: string
  message_id: string | null
  msg_idx?: string
  direction: Direction
  sender: { id: string; name: string; avatar?: string; role?: string }
  timestamp: number
  segments: MsgSeg[]
  reply?: { message_id?: string; msg_idx?: string; text?: string; user_name?: string }
  recalled: boolean
  can_recall: boolean
  forward: boolean
  forward_id?: string
  chat_record: boolean
  media_expired: boolean
  media: MediaRef[]
  revision: number
}

export interface SessionPage {
  items: Session[]
  total: number
  has_more: boolean
  next_cursor: string | null
}

export interface MessagePage {
  items: Message[]
  next_before: number | null
  has_more: boolean
  cursor: number
}

export interface BotOpsBot {
  platform: string
  bot_id: string
  name?: string
  avatar: string
  capabilities: {
    send: boolean
    file: boolean
    list_groups: boolean
    leave: boolean
    manage: boolean
    whole_ban: boolean
    recall: boolean
  }
}

export interface Activity {
  platform: string
  bot_id: string
  kind: TargetKind
  target_id: string
  activity_id: number
  last_seen: number
  name: string
}

export interface SendPayload {
  mode?: 'plain' | 'markdown' | 'card' | 'rich'
  markdown?: string
  card?: { type: 'tuwen'; content: Record<string, string> }
  platform: string
  bot_id: string
  target_type: TargetKind
  target_id: string
  text?: string
  images?: string[]
  videos?: Array<{ data: string; name: string }>
  voices?: Array<{ data: string; name: string }>
  files?: Array<{ data: string; name: string }>
  mentions?: Array<{ user_id: string; name: string }>
  reply_to?: string
}

export interface MessageChanges {
  items: Message[]
  cursor: number
  has_more: boolean
}
