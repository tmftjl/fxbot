import type { BotOpsMessage, BotOpsMention } from '@/api/botops'
import type { ReadingPosition } from './useChatScroll'
import { clearImageSizes } from './botOpsImageSizes'

export interface Attachment {
  kind: 'image' | 'video' | 'voice'
  file: File
  name: string
}

export interface BotOpsSession {
  messages: BotOpsMessage[]
  position: ReadingPosition
  before: number | null
  cursor: number
  detached: boolean
  draft: string
  attachments: Attachment[]
  mentions: BotOpsMention[]
  quote: BotOpsMessage | null
  sending: boolean
}

// 页面卸载后仍保留近期会话；不把聊天和附件写入 localStorage。
export const botOpsSessions = new Map<string, BotOpsSession>()
export const targetLists = new Map<string, { id: string; name: string; lastSeen: number; pinned: boolean; activityId?: number }[]>()
export const botOpsSelection = { botKey: '', mode: 'group' as 'group' | 'private', targetId: '' }

export function clearBotOpsSessions() {
  clearImageSizes()
  botOpsSessions.clear()
  targetLists.clear()
  botOpsSelection.botKey = ''
  botOpsSelection.targetId = ''
}

export function rememberSession(key: string, value: BotOpsSession) {
  botOpsSessions.delete(key)
  botOpsSessions.set(key, value)
  while (botOpsSessions.size > 10) {
    const oldest = Array.from(botOpsSessions.entries()).find(([, session]) => !session.sending)
    if (!oldest) break
    botOpsSessions.delete(oldest[0])
  }
}
