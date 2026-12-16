import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowDown,
  Bot,
  DoorOpen,
  Loader2,
  MessageSquare,
  RefreshCw,
  Search,
  UserMinus,
  Users,
  Volume2,
  VolumeX,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { toast } from 'sonner'

import { Composer, type ComposerHandle } from '@/components/session-chat/Composer'
import { MessageRow } from '@/components/session-chat/MessageRow'
import { ForwardAvatar, SegmentView } from '@/components/session-chat/SegmentView'
import { SessionList } from '@/components/session-chat/SessionList'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import {
  ApiError,
  BackendUnreachableError,
  clearToken,
  getApiErrorMessage,
} from '@/lib/api/client'
import {
  botOpsApi,
  type BotOpsActivity,
  type BotOpsBot,
  type BotOpsCapabilities,
  type BotOpsForwardNode,
  type BotOpsKindFilter,
  type BotOpsMember,
  type BotOpsMessage,
  type BotOpsSession,
  type BotOpsWsFrame,
  type MsgSeg,
  type SendPayload,
  type SendTarget,
} from '@/lib/api/botops'
import { cn } from '@/lib/utils'

type ConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'disconnected' | 'error' | 'auth'
type MergeMode = 'replace' | 'older' | 'incoming' | 'silent'
type MessageErrorKind = 'initial' | 'older' | 'sync'

type ConfirmState =
  | { kind: 'recall'; message: BotOpsMessage }
  | { kind: 'leave' }
  | { kind: 'kick'; member: BotOpsMember }
  | { kind: 'whole-ban' }

interface Subscription {
  platform: string
  bot_id: string
  kind: 'group' | 'private'
  target_id: string
  version: number
}

interface ForwardState {
  open: boolean
  loading: boolean
  error: string
  title: string
  nodes: BotOpsForwardNode[]
}

const PAGE_SIZE = 20
const SESSION_LIMIT = 30
const MAX_MESSAGES = 600
const MUTE_OPTIONS = [
  { label: '解除', value: 0 },
  { label: '10 分钟', value: 600 },
  { label: '1 小时', value: 3600 },
  { label: '1 天', value: 86400 },
  { label: '7 天', value: 604800 },
  { label: '30 天', value: 2592000 },
]

const ROLE_LABELS: Record<string, string> = { owner: '群主', admin: '管理员', member: '成员' }

const CONNECTION_META: Record<ConnectionState, { label: string; className: string }> = {
  connecting: { label: '连接中…', className: 'border-amber-500/30 bg-amber-500/10 text-amber-600' },
  connected: { label: '实时连接正常', className: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600' },
  reconnecting: { label: '重连中…', className: 'border-amber-500/30 bg-amber-500/10 text-amber-600' },
  disconnected: { label: '未连接', className: 'border-border/60 bg-muted text-muted-foreground' },
  error: { label: '连接异常', className: 'border-destructive/30 bg-destructive/10 text-destructive' },
  auth: { label: '鉴权失效，请重新登录', className: 'border-destructive/30 bg-destructive/10 text-destructive' },
}

function sortSessions(items: BotOpsSession[]): BotOpsSession[] {
  return [...items].sort((left, right) => {
    if (left.pinned !== right.pinned) return left.pinned ? -1 : 1
    if (left.last_time !== right.last_time) return right.last_time - left.last_time
    return left.key < right.key ? -1 : left.key > right.key ? 1 : 0
  })
}

function botKeyOf(bot: BotOpsBot): string {
  return `${bot.platform}:${bot.bot_id}`
}

function initialOf(name: string, fallback = ''): string {
  const text = (name || fallback || '?').trim()
  const cleaned = text.replace(/^[^\p{L}\p{N}]+/u, '')
  return (cleaned || text || '?').slice(0, 1).toUpperCase()
}

function senderName(message: BotOpsMessage): string {
  return message.sender?.name || message.user_name || message.sender?.id || message.user_id || '未知用户'
}

function senderId(message: BotOpsMessage): string {
  return message.sender?.id || message.user_id || ''
}

function timestampOf(message: BotOpsMessage): number {
  return Number(message.timestamp ?? message.created_at ?? 0)
}

function dividerLabel(value: number): string {
  const date = new Date(value * 1000)
  const now = new Date()
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  return sameDay
    ? date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
    : date.toLocaleString('zh-CN', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      })
}

function isUnknownResult(error: unknown): boolean {
  if (error instanceof BackendUnreachableError) return true
  // 5xx 中只有 503（Bot 离线）是确定未发送；其余服务端/上游错误按结果未知处理。
  if (error instanceof ApiError) return error.status >= 500 && error.status !== 503
  if (error instanceof DOMException && error.name === 'AbortError') return true
  if (error instanceof Error) return /timeout|timed out|超时|aborted|network/i.test(error.message)
  return false
}

export default function BotOpsPage() {
  /* ------------------------------- Bot 与会话 ------------------------------- */
  const [bots, setBots] = useState<BotOpsBot[]>([])
  const [botsLoading, setBotsLoading] = useState(true)
  const [botsError, setBotsError] = useState('')
  const [selectedBotKey, setSelectedBotKey] = useState('')
  const selectedBot = bots.find((bot) => botKeyOf(bot) === selectedBotKey) || null
  const botRef = useRef<BotOpsBot | null>(null)
  botRef.current = selectedBot

  const [kindFilter, setKindFilter] = useState<BotOpsKindFilter>('all')
  const [search, setSearch] = useState('')
  const [appliedSearch, setAppliedSearch] = useState('')
  const [sessions, setSessions] = useState<BotOpsSession[]>([])
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [sessionsLoadingMore, setSessionsLoadingMore] = useState(false)
  const [sessionsError, setSessionsError] = useState('')
  const [sessionsHasMore, setSessionsHasMore] = useState(false)
  const sessionsCursorRef = useRef<string | null>(null)
  const sessionsHasMoreRef = useRef(false)
  const sessionsLoadingRef = useRef(false)
  const sessionsLoadingMoreRef = useRef(false)
  const sessionsAbortRef = useRef<AbortController | null>(null)
  const sessionsSeqRef = useRef(0)

  const [activeSession, setActiveSession] = useState<BotOpsSession | null>(null)
  const activeSessionRef = useRef<BotOpsSession | null>(null)
  activeSessionRef.current = activeSession

  /* --------------------------------- 消息 --------------------------------- */
  const [messages, setMessages] = useState<BotOpsMessage[]>([])
  const messagesRef = useRef<BotOpsMessage[]>([])
  const messagesMapRef = useRef<Map<number, BotOpsMessage>>(new Map())
  const [messagesLoading, setMessagesLoading] = useState(false)
  const [messagesError, setMessagesError] = useState('')
  const messageErrorKindRef = useRef<MessageErrorKind>('initial')
  const [hasOlder, setHasOlder] = useState(false)
  const hasOlderRef = useRef(false)
  const nextBeforeRef = useRef<number | null>(null)
  const cursorRef = useRef(0)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const loadingOlderRef = useRef(false)
  const conversationVersionRef = useRef(0)
  const messageAbortRef = useRef<AbortController | null>(null)
  const olderAbortRef = useRef<AbortController | null>(null)
  const resyncChainRef = useRef<Promise<void> | null>(null)
  const syncRequiredRef = useRef(false)
  const syncGenerationRef = useRef(0)
  const [highlightedId, setHighlightedId] = useState<number | null>(null)
  const highlightTimerRef = useRef<number | undefined>(undefined)

  const scrollRef = useRef<HTMLDivElement | null>(null)
  const messageContentRef = useRef<HTMLDivElement | null>(null)
  const pinnedRef = useRef(true)
  const [pinned, setPinned] = useState(true)
  const unreadRef = useRef(0)
  const [unread, setUnread] = useState(0)
  const pendingAnchorRef = useRef<{ height: number; top: number } | null>(null)
  const pendingBottomRef = useRef(false)
  const smoothBottomRef = useRef(false)
  const autoScrollingRef = useRef(false)
  const mediaFrameRef = useRef(0)

  /* --------------------------------- WS ---------------------------------- */
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting')
  const socketRef = useRef<WebSocket | null>(null)
  const reconnectTimerRef = useRef<number | undefined>(undefined)
  const reconnectAttemptRef = useRef(0)
  const heartbeatTimerRef = useRef<number | undefined>(undefined)
  const lastSeenRef = useRef(0)
  const disposedRef = useRef(false)
  const authFailedRef = useRef(false)
  const subscriptionRef = useRef<Subscription | null>(null)
  const subscriptionVersionRef = useRef(0)
  const sessionReadyRef = useRef(false)
  const frameHandlerRef = useRef<(frame: BotOpsWsFrame) => void>(() => {})
  const connectSocketRef = useRef<() => void>(() => {})
  const reloadRef = useRef<() => void>(() => {})
  const manualReconnectRef = useRef<() => void>(() => {})

  /* ------------------------------ 发送与群管理 ------------------------------ */
  const composerRef = useRef<ComposerHandle | null>(null)
  const [sendError, setSendError] = useState('')
  const [sendUnknown, setSendUnknown] = useState(false)

  const [membersOpen, setMembersOpen] = useState(false)
  const [members, setMembers] = useState<BotOpsMember[]>([])
  const [membersLoading, setMembersLoading] = useState(false)
  const [membersError, setMembersError] = useState('')
  const membersRef = useRef<BotOpsMember[]>([])
  const membersKeyRef = useRef('')
  const [muteMember, setMuteMember] = useState<BotOpsMember | null>(null)
  const [muteSeconds, setMuteSeconds] = useState(600)
  const [muteBusy, setMuteBusy] = useState(false)
  const [wholeBanEnabled, setWholeBanEnabled] = useState(false)

  const [confirm, setConfirm] = useState<ConfirmState | null>(null)
  const [kickReject, setKickReject] = useState(false)
  const [actionBusy, setActionBusy] = useState(false)

  const [forward, setForward] = useState<ForwardState>({
    open: false,
    loading: false,
    error: '',
    title: '',
    nodes: [],
  })

  /* ---------------------------------- 消息合并 --------------------------------- */
  function mergeMessages(items: BotOpsMessage[], mode: MergeMode) {
    if (!Array.isArray(items) || items.length === 0) {
      if (mode === 'replace') {
        messagesMapRef.current.clear()
        messagesRef.current = []
        setMessages([])
        pinnedRef.current = true
        setPinned(true)
        unreadRef.current = 0
        setUnread(0)
        pendingAnchorRef.current = null
        pendingBottomRef.current = true
      }
      return
    }
    const map = messagesMapRef.current
    if (mode === 'replace') map.clear()
    let added = 0
    let changed = mode === 'replace'
    const appended: BotOpsMessage[] = []
    let requiresSort = mode === 'replace' || mode === 'older'
    const lastId = messagesRef.current.at(-1)?.id ?? 0
    for (const item of items) {
      if (!item || typeof item.id !== 'number') continue
      const old = map.get(item.id)
      if (old && old.revision >= item.revision) continue
      changed = true
      if (!old) appended.push(item)
      if (!old && item.id <= lastId) requiresSort = true
      if (!old && mode === 'incoming') added += 1
      map.set(item.id, item)
    }
    if (!changed) return
    let list = requiresSort
      ? Array.from(map.values()).sort((left, right) => left.id - right.id)
      : [...messagesRef.current.map((item) => map.get(item.id)!), ...appended.sort((a, b) => a.id - b.id)]
    if (mode === 'incoming' && pinnedRef.current && list.length > MAX_MESSAGES) {
      const dropped = list.slice(0, list.length - MAX_MESSAGES)
      for (const item of dropped) map.delete(item.id)
      list = list.slice(-MAX_MESSAGES)
      // 被裁掉的旧消息仍在服务端；把补史游标回退到当前最早一条，
      // 用户继续上滚时可以按 id 重新取回，不会留下空洞。
      if (list.length > 0) {
        nextBeforeRef.current = list[0]!.id
        hasOlderRef.current = true
        setHasOlder(true)
      }
    }
    messagesRef.current = list
    setMessages(list)

    if (mode === 'replace') {
      pinnedRef.current = true
      setPinned(true)
      unreadRef.current = 0
      setUnread(0)
      pendingAnchorRef.current = null
      pendingBottomRef.current = true
    } else if (mode === 'incoming') {
      if (pinnedRef.current) {
        smoothBottomRef.current = true
        pendingBottomRef.current = true
      } else if (added > 0) {
        unreadRef.current += added
        setUnread(unreadRef.current)
      }
    }
  }

  function advanceCursor(items: BotOpsMessage[]) {
    let cursor = cursorRef.current
    for (const item of items) {
      if (typeof item.revision === 'number' && item.revision > cursor) cursor = item.revision
    }
    cursorRef.current = cursor
  }

  /* ---------------------------------- WS ---------------------------------- */
  function sendRaw(payload: Record<string, unknown>): boolean {
    const socket = socketRef.current
    if (!socket || socket.readyState !== WebSocket.OPEN) return false
    socket.send(JSON.stringify(payload))
    return true
  }

  function unsubscribeActive() {
    subscriptionRef.current = null
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      sendRaw({ action: 'unsubscribe' })
    }
  }

  function subscribeActive() {
    const socket = socketRef.current
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!socket || socket.readyState !== WebSocket.OPEN) return
    if (!session || !bot || !sessionReadyRef.current) return
    const version = subscriptionVersionRef.current + 1
    subscriptionVersionRef.current = version
    subscriptionRef.current = {
      platform: bot.platform,
      bot_id: bot.bot_id,
      kind: session.kind,
      target_id: session.target_id,
      version,
    }
    sendRaw({
      action: 'subscribe',
      platform: bot.platform,
      bot_id: bot.bot_id,
      kind: session.kind,
      target_id: session.target_id,
      cursor: cursorRef.current,
      version,
    })
  }

  async function resyncChanges(): Promise<void> {
    syncRequiredRef.current = true
    syncGenerationRef.current += 1
    if (resyncChainRef.current) return resyncChainRef.current
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!session || !bot) return
    const version = conversationVersionRef.current
    const task = (async () => {
      let cursor = cursorRef.current
      try {
        while (version === conversationVersionRef.current && !disposedRef.current) {
          const generation = syncGenerationRef.current
          const data = await botOpsApi.changes({
            platform: bot.platform,
            bot_id: bot.bot_id,
            target_id: session.target_id,
            kind: session.kind,
            cursor,
          })
          if (version !== conversationVersionRef.current) return
          mergeMessages(data.items, 'incoming')
          const nextCursor = Number(data.cursor) || cursor
          if (data.has_more && nextCursor <= cursor) throw new Error('同步游标未推进，请重试')
          cursor = nextCursor
          cursorRef.current = cursor
          if (!data.has_more && generation === syncGenerationRef.current) {
            syncRequiredRef.current = false
            break
          }
        }
        if (version !== conversationVersionRef.current || disposedRef.current) return
        setMessagesError('')
      } catch (error) {
        if (version !== conversationVersionRef.current) return
        if (error instanceof ApiError && error.status === 409) {
          toast.info('同步游标已失效，正在重新加载当前会话')
          reloadRef.current()
          return
        }
        messageErrorKindRef.current = 'sync'
        setMessagesError(getApiErrorMessage(error, '同步失败，点击重试'))
      }
    })()
    resyncChainRef.current = task
    void task.finally(() => {
      if (resyncChainRef.current === task) resyncChainRef.current = null
    })
    return task
  }

  function updateActivity(items: BotOpsActivity[]) {
    const bot = botRef.current
    if (!bot || items.length === 0) return
    const byTarget = new Map<string, BotOpsActivity>()
    for (const item of items) {
      if (item.platform !== bot.platform || item.bot_id !== bot.bot_id) continue
      const previous = byTarget.get(`${item.kind}:${item.target_id}`)
      if (!previous || Number(item.activity_id) >= Number(previous.activity_id)) {
        byTarget.set(`${item.kind}:${item.target_id}`, item)
      }
    }
    if (byTarget.size === 0) return
    setSessions((current) => {
      let changed = false
      const next = current.map((session) => {
        const hit = byTarget.get(`${session.kind}:${session.target_id}`)
        if (!hit) return session
        const last = Math.max(session.last_time, Number(hit.last_seen) || 0)
        const name = session.name || hit.name || ''
        const preview = hit.last_preview !== undefined ? hit.last_preview : session.last_preview
        if (
          last === session.last_time &&
          name === session.name &&
          preview === session.last_preview
        ) {
          return session
        }
        changed = true
        return { ...session, last_time: last, name, last_preview: preview }
      })
      return changed ? sortSessions(next) : current
    })
  }

  function handleFrame(frame: BotOpsWsFrame) {
    if (frame.type === 'ping') {
      sendRaw({ action: 'ping' })
      return
    }
    if (frame.type === 'pong' || frame.type === 'unsubscribed') return
    if (frame.type === 'activity') {
      updateActivity(frame.data || [])
      return
    }
    if (frame.type === 'error') {
      toast.error(frame.detail || '实时同步出错')
      return
    }

    const subscription = subscriptionRef.current
    if (!subscription) return
    if (
      frame.platform !== subscription.platform ||
      frame.bot_id !== subscription.bot_id ||
      frame.kind !== subscription.kind ||
      frame.target_id !== subscription.target_id ||
      frame.version !== subscription.version
    ) {
      return
    }

    if (frame.type === 'subscribed') {
      setConnectionState('connected')
      return
    }
    if (frame.type === 'resync') {
      void resyncChanges()
      return
    }
    if (frame.type === 'batch') {
      if (frame.reset) {
        void resyncChanges()
        return
      }
      if (frame.data?.length) {
        mergeMessages(frame.data, 'incoming')
        if (!syncRequiredRef.current) advanceCursor(frame.data)
      }
    }
  }

  function stopHeartbeat() {
    if (heartbeatTimerRef.current !== undefined) {
      window.clearInterval(heartbeatTimerRef.current)
      heartbeatTimerRef.current = undefined
    }
  }

  function startHeartbeat(socket: WebSocket) {
    stopHeartbeat()
    heartbeatTimerRef.current = window.setInterval(() => {
      if (socketRef.current !== socket || socket.readyState !== WebSocket.OPEN) return
      if (Date.now() - lastSeenRef.current > 45000) {
        socket.close()
        return
      }
      sendRaw({ action: 'ping' })
    }, 20000)
  }

  function scheduleReconnect() {
    if (disposedRef.current || authFailedRef.current) return
    if (reconnectTimerRef.current !== undefined) return
    reconnectAttemptRef.current += 1
    const base = Math.min(30000, 1000 * 2 ** Math.min(reconnectAttemptRef.current - 1, 5))
    const delay = Math.min(30000, Math.round(base + base * 0.2 * Math.random()))
    setConnectionState('reconnecting')
    reconnectTimerRef.current = window.setTimeout(() => {
      reconnectTimerRef.current = undefined
      connectSocketRef.current()
    }, delay)
  }

  function connectSocket() {
    if (disposedRef.current || authFailedRef.current) return
    const current = socketRef.current
    if (current && (current.readyState === WebSocket.CONNECTING || current.readyState === WebSocket.OPEN)) {
      return
    }
    setConnectionState(reconnectAttemptRef.current > 0 ? 'reconnecting' : 'connecting')
    let socket: WebSocket
    try {
      socket = new WebSocket(botOpsApi.wsUrl())
    } catch {
      scheduleReconnect()
      return
    }
    socketRef.current = socket

    socket.onopen = () => {
      if (socketRef.current !== socket) return
      reconnectAttemptRef.current = 0
      lastSeenRef.current = Date.now()
      setConnectionState('connected')
      startHeartbeat(socket)
      subscribeActive()
    }
    socket.onmessage = (event) => {
      if (socketRef.current !== socket) return
      lastSeenRef.current = Date.now()
      let frame: BotOpsWsFrame
      try {
        frame = JSON.parse(String(event.data)) as BotOpsWsFrame
      } catch {
        return
      }
      frameHandlerRef.current(frame)
    }
    socket.onerror = () => {
      // 错误后浏览器会触发 close，由 onclose 统一处理重连。
    }
    socket.onclose = (event) => {
      stopHeartbeat()
      if (socketRef.current !== socket) return
      socketRef.current = null
      subscriptionRef.current = null
      if (disposedRef.current) return
      if (event.code === 1008) {
        authFailedRef.current = true
        setConnectionState('auth')
        toast.error('登录状态已失效，请重新登录')
        clearToken()
        return
      }
      scheduleReconnect()
    }
  }

  function manualReconnect() {
    if (authFailedRef.current) {
      clearToken()
      return
    }
    if (reconnectTimerRef.current !== undefined) {
      window.clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = undefined
    }
    const socket = socketRef.current
    socketRef.current = null
    socket?.close()
    reconnectAttemptRef.current = 0
    connectSocketRef.current()
  }

  frameHandlerRef.current = handleFrame
  connectSocketRef.current = connectSocket
  manualReconnectRef.current = manualReconnect

  /* -------------------------------- 会话切换 -------------------------------- */
  function clearConversation() {
    conversationVersionRef.current += 1
    messageAbortRef.current?.abort()
    olderAbortRef.current?.abort()
    unsubscribeActive()
    sessionReadyRef.current = false
    activeSessionRef.current = null
    setActiveSession(null)
    messagesMapRef.current.clear()
    messagesRef.current = []
    setMessages([])
    cursorRef.current = 0
    syncRequiredRef.current = false
    resyncChainRef.current = null
    nextBeforeRef.current = null
    hasOlderRef.current = false
    setHasOlder(false)
    setMessagesLoading(false)
    setLoadingOlder(false)
    loadingOlderRef.current = false
    setMessagesError('')
    messageErrorKindRef.current = 'initial'
    unreadRef.current = 0
    setUnread(0)
    pinnedRef.current = true
    setPinned(true)
    pendingAnchorRef.current = null
    pendingBottomRef.current = false
    autoScrollingRef.current = false
    smoothBottomRef.current = false
    membersRef.current = []
    membersKeyRef.current = ''
    setMembers([])
    setMembersOpen(false)
    setMembersError('')
    setMuteMember(null)
    setConfirm(null)
    setWholeBanEnabled(false)
    setSendError('')
    setSendUnknown(false)
    setForward((state) => ({ ...state, open: false }))
    if (highlightTimerRef.current !== undefined) {
      window.clearTimeout(highlightTimerRef.current)
      highlightTimerRef.current = undefined
    }
  }

  async function openSession(session: BotOpsSession, force = false) {
    if (!force && activeSessionRef.current?.key === session.key) return
    const bot = botRef.current
    if (!bot) return

    conversationVersionRef.current += 1
    const version = conversationVersionRef.current
    messageAbortRef.current?.abort()
    olderAbortRef.current?.abort()
    unsubscribeActive()
    sessionReadyRef.current = false

    activeSessionRef.current = session
    setActiveSession(session)
    messagesMapRef.current.clear()
    messagesRef.current = []
    setMessages([])
    cursorRef.current = 0
    syncRequiredRef.current = false
    resyncChainRef.current = null
    nextBeforeRef.current = null
    hasOlderRef.current = false
    setHasOlder(false)
    setMessagesLoading(true)
    loadingOlderRef.current = false
    setLoadingOlder(false)
    setMessagesError('')
    messageErrorKindRef.current = 'initial'
    unreadRef.current = 0
    setUnread(0)
    pinnedRef.current = true
    setPinned(true)
    pendingAnchorRef.current = null
    pendingBottomRef.current = false
    autoScrollingRef.current = false
    smoothBottomRef.current = false
    setHighlightedId(null)
    membersRef.current = []
    membersKeyRef.current = ''
    setMembers([])
    setMembersOpen(false)
    setMembersError('')
    setMuteMember(null)
    setConfirm(null)
    setWholeBanEnabled(false)
    setSendError('')
    setSendUnknown(false)
    setForward((state) => ({ ...state, open: false }))

    const controller = new AbortController()
    messageAbortRef.current = controller
    try {
      const data = await botOpsApi.messages(
        {
          platform: bot.platform,
          bot_id: bot.bot_id,
          group_id: session.target_id,
          kind: session.kind,
          limit: PAGE_SIZE,
        },
        { signal: controller.signal },
      )
      if (version !== conversationVersionRef.current) return
      mergeMessages([...data.items].reverse(), 'replace')
      cursorRef.current = Number(data.cursor) || 0
      nextBeforeRef.current = data.next_before
      hasOlderRef.current = data.has_more
      setHasOlder(data.has_more)
      sessionReadyRef.current = true
      subscribeActive()
    } catch (error) {
      if (version !== conversationVersionRef.current || controller.signal.aborted) return
      messageErrorKindRef.current = 'initial'
      setMessagesError(getApiErrorMessage(error, '加载消息失败，点击重试'))
    } finally {
      if (version === conversationVersionRef.current) setMessagesLoading(false)
    }
  }
  reloadRef.current = () => {
    const session = activeSessionRef.current
    if (session) void openSession(session, true)
  }

  /* -------------------------------- 会话列表 -------------------------------- */
  async function fetchSessions(mode: 'reset' | 'more'): Promise<void> {
    const bot = botRef.current
    if (!bot) return
    if (mode === 'more') {
      if (sessionsLoadingMoreRef.current || !sessionsHasMoreRef.current || !sessionsCursorRef.current) {
        return
      }
    }
    const seq = sessionsSeqRef.current + 1
    sessionsSeqRef.current = seq

    let controller: AbortController | null = null
    if (mode === 'reset') {
      sessionsAbortRef.current?.abort()
      controller = new AbortController()
      sessionsAbortRef.current = controller
      sessionsCursorRef.current = null
      sessionsHasMoreRef.current = false
      setSessionsHasMore(false)
      sessionsLoadingRef.current = true
      setSessionsLoading(true)
    } else {
      sessionsLoadingMoreRef.current = true
      setSessionsLoadingMore(true)
    }
    setSessionsError('')

    try {
      const data = await botOpsApi.sessions(
        {
          platform: bot.platform,
          bot_id: bot.bot_id,
          kind: kindFilter,
          q: appliedSearch,
          limit: SESSION_LIMIT,
          cursor: mode === 'more' ? sessionsCursorRef.current : null,
        },
        controller ? { signal: controller.signal } : undefined,
      )
      if (seq !== sessionsSeqRef.current) return
      setSessions((current) => {
        if (mode === 'reset') return data.items
        const seen = new Set(current.map((item) => item.key))
        return [...current, ...data.items.filter((item) => !seen.has(item.key))]
      })
      sessionsCursorRef.current = data.next_cursor
      sessionsHasMoreRef.current = data.has_more
      setSessionsHasMore(data.has_more)
    } catch (error) {
      if (seq !== sessionsSeqRef.current) return
      if (controller?.signal.aborted) return
      if (error instanceof ApiError && error.status === 409 && mode === 'more') {
        toast.info('会话列表已更新，已回到第一页')
        sessionsCursorRef.current = null
        sessionsHasMoreRef.current = false
        sessionsLoadingMoreRef.current = false
        setSessionsLoadingMore(false)
        await fetchSessions('reset')
        return
      }
      setSessionsError(getApiErrorMessage(error, '加载会话列表失败'))
    } finally {
      if (seq === sessionsSeqRef.current) {
        if (mode === 'reset') {
          sessionsLoadingRef.current = false
          setSessionsLoading(false)
        } else {
          sessionsLoadingMoreRef.current = false
          setSessionsLoadingMore(false)
        }
      }
    }
  }

  function handleBotChange(value: string) {
    if (value === selectedBotKey) return
    clearConversation()
    setSelectedBotKey(value)
    setSessions([])
    setSessionsError('')
    sessionsCursorRef.current = null
    sessionsHasMoreRef.current = false
    setSessionsHasMore(false)
    setSearch('')
    setAppliedSearch('')
    setKindFilter('all')
  }

  function togglePin(session: BotOpsSession) {
    const bot = selectedBot
    if (!bot) return
    const next = !session.pinned
    void botOpsApi
      .pin({
        platform: bot.platform,
        bot_id: bot.bot_id,
        target_type: session.kind,
        target_id: session.target_id,
        pinned: next,
      })
      .then(async () => {
        toast.success(next ? '已置顶会话' : '已取消置顶')
        setActiveSession((current) =>
          current && current.key === session.key ? { ...current, pinned: next } : current,
        )
        sessionsCursorRef.current = null
        await fetchSessions('reset')
      })
      .catch((error) => toast.error(getApiErrorMessage(error, '置顶失败')))
  }

  /* ---------------------------------- 发送 ---------------------------------- */
  function targetOf(session: BotOpsSession): SendTarget | null {
    const bot = selectedBot
    if (!bot) return null
    return {
      platform: bot.platform,
      bot_id: bot.bot_id,
      target_type: session.kind,
      target_id: session.target_id,
    }
  }

  async function handleSend(payload: SendPayload): Promise<boolean> {
    const sendingSession = activeSessionRef.current
    const sendingKey = sendingSession?.key || ''
    setSendError('')
    setSendUnknown(false)
    try {
      await botOpsApi.send(payload)
      const now = Math.floor(Date.now() / 1000)
      if (sendingSession) {
        const preview = payload.files
          ? `[文件] ${payload.files[0]?.name || ''}`.trim()
          : payload.markdown || payload.card?.content.title || payload.text || '[媒体消息]'
        setSessions((current) =>
          sortSessions(
            current.map((item) =>
              item.key === sendingSession.key ? { ...item, last_time: now, last_preview: preview } : item,
            ),
          ),
        )
      }
      toast.success(payload.files ? '文件已发送' : '消息已发送')
      if (activeSessionRef.current?.key === sendingKey) {
        scrollToBottom()
        void resyncChanges()
      }
      return true
    } catch (error) {
      const message = getApiErrorMessage(error, '发送失败')
      const unknown = isUnknownResult(error)
      if (activeSessionRef.current?.key === sendingKey) {
        setSendError(message)
        setSendUnknown(unknown)
      }
      toast.error(unknown ? '发送结果未知，请刷新确认历史' : message)
      return false
    }
  }

  /* ---------------------------------- 滚动 ---------------------------------- */
  function scrollToBottom() {
    const box = scrollRef.current
    if (!box) return
    autoScrollingRef.current = true
    box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
    pinnedRef.current = true
    setPinned(true)
    unreadRef.current = 0
    setUnread(0)
  }

  function handleScroll() {
    const box = scrollRef.current
    if (!box) return
    const distance = box.scrollHeight - box.scrollTop - box.clientHeight
    if (autoScrollingRef.current && distance > 8) return
    autoScrollingRef.current = false
    const nextPinned = distance <= 80
    if (nextPinned !== pinnedRef.current) {
      pinnedRef.current = nextPinned
      setPinned(nextPinned)
    }
    if (nextPinned && unreadRef.current > 0) {
      unreadRef.current = 0
      setUnread(0)
    }
    if (box.scrollTop <= 60 && hasOlderRef.current && !loadingOlderRef.current) {
      void loadOlder()
    }
  }

  async function loadOlder() {
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!session || !bot) return
    if (loadingOlderRef.current || !hasOlderRef.current || nextBeforeRef.current === null) return
    const version = conversationVersionRef.current
    const box = scrollRef.current
    const anchor = box ? { height: box.scrollHeight, top: box.scrollTop } : null
    loadingOlderRef.current = true
    setLoadingOlder(true)
    const controller = new AbortController()
    olderAbortRef.current = controller
    try {
      const data = await botOpsApi.messages(
        {
          platform: bot.platform,
          bot_id: bot.bot_id,
          group_id: session.target_id,
          kind: session.kind,
          limit: PAGE_SIZE,
          before_id: nextBeforeRef.current,
        },
        { signal: controller.signal },
      )
      if (version !== conversationVersionRef.current) return
      if (anchor) pendingAnchorRef.current = anchor
      mergeMessages([...data.items].reverse(), 'older')
      nextBeforeRef.current = data.next_before
      hasOlderRef.current = data.has_more
      setHasOlder(data.has_more)
      setMessagesError('')
    } catch (error) {
      if (version !== conversationVersionRef.current || controller.signal.aborted) return
      messageErrorKindRef.current = 'older'
      setMessagesError(getApiErrorMessage(error, '加载更早消息失败，点击重试'))
    } finally {
      if (version === conversationVersionRef.current) {
        loadingOlderRef.current = false
        setLoadingOlder(false)
      }
    }
  }

  const mediaLoadQueuedRef = useRef(false)
  function handleMediaLoad() {
    if (!pinnedRef.current || mediaLoadQueuedRef.current) return
    mediaLoadQueuedRef.current = true
    mediaFrameRef.current = window.requestAnimationFrame(() => {
      mediaLoadQueuedRef.current = false
      if (!pinnedRef.current) return
      const box = scrollRef.current
      if (box) {
        autoScrollingRef.current = true
        box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
      }
    })
  }

  useLayoutEffect(() => {
    const box = scrollRef.current
    if (!box) return
    if (pendingBottomRef.current) {
      pendingBottomRef.current = false
      pendingAnchorRef.current = null
      if (smoothBottomRef.current) {
        smoothBottomRef.current = false
        autoScrollingRef.current = true
        mediaFrameRef.current = window.requestAnimationFrame(() => {
          if (pinnedRef.current) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
        })
      } else {
        box.scrollTop = box.scrollHeight
      }
      return
    }
    const anchor = pendingAnchorRef.current
    if (anchor) {
      pendingAnchorRef.current = null
      box.scrollTop = box.scrollHeight - anchor.height + anchor.top
    }
  }, [messages])

  useEffect(() => {
    const box = scrollRef.current
    if (!box || !hasOlder || messagesLoading) return
    if (box.scrollHeight <= box.clientHeight + 80 && !loadingOlderRef.current) {
      void loadOlder()
    }
  }, [messages, hasOlder, messagesLoading])

  /* ---------------------------------- 操作 ---------------------------------- */
  function retryMessages() {
    const session = activeSessionRef.current
    if (!session) return
    if (messageErrorKindRef.current === 'initial' || messagesRef.current.length === 0) {
      void openSession(session, true)
    } else if (messageErrorKindRef.current === 'older') {
      void loadOlder()
    } else {
      void resyncChanges()
    }
  }

  async function jumpReply(message: BotOpsMessage) {
    const replySegment = (message.segments || []).find(
      (seg): seg is Extract<MsgSeg, { type: 'reply' }> => seg.type === 'reply',
    )
    const reply = message.reply || replySegment
    if (!reply) return
    const messageId = reply.message_id || ''
    const msgIdx = message.reply?.msg_idx || ''
    const findLoaded = () =>
      messagesRef.current.find(
        (item) =>
          (!!messageId && item.message_id === messageId) ||
          (!!msgIdx && item.msg_idx === msgIdx),
      )
    const highlightTarget = (target: BotOpsMessage, delay = 0) => {
      const scrollTo = () => {
        const element = scrollRef.current?.querySelector<HTMLElement>(`[data-message-id="${target.id}"]`)
        if (!element) return
        element.scrollIntoView({ block: 'center', behavior: 'smooth' })
        setHighlightedId(target.id)
        if (highlightTimerRef.current !== undefined) window.clearTimeout(highlightTimerRef.current)
        highlightTimerRef.current = window.setTimeout(() => {
          setHighlightedId(null)
          highlightTimerRef.current = undefined
        }, 1600)
      }
      if (delay > 0) window.setTimeout(scrollTo, delay)
      else scrollTo()
    }

    let target = findLoaded()
    if (!target) {
      const session = activeSessionRef.current
      const bot = botRef.current
      if (!session || !bot || (!messageId && !msgIdx)) {
        toast.info('原消息不在当前已加载的记录中')
        return
      }
      const version = conversationVersionRef.current
      try {
        const data = await botOpsApi.locateMessage({
          platform: bot.platform,
          bot_id: bot.bot_id,
          group_id: session.target_id,
          kind: session.kind,
          message_id: messageId || undefined,
          msg_idx: msgIdx || undefined,
        })
        if (version !== conversationVersionRef.current) return
        if (!data.found || data.target_id == null) {
          toast.info('原消息不在当前已加载的记录中')
          return
        }
        const list = [...data.items].sort((left, right) => left.id - right.id)
        const map = messagesMapRef.current
        map.clear()
        for (const item of list) map.set(item.id, item)
        messagesRef.current = list
        setMessages(list)
        cursorRef.current = Math.max(cursorRef.current, Number(data.cursor) || 0)
        nextBeforeRef.current = data.next_before
        hasOlderRef.current = Boolean(data.has_more)
        setHasOlder(Boolean(data.has_more))
        pinnedRef.current = false
        setPinned(false)
        target = list.find((item) => item.id === data.target_id)
        if (!target) {
          toast.info('原消息不在当前已加载的记录中')
          return
        }
        highlightTarget(target, 40)
        return
      } catch (error) {
        if (version !== conversationVersionRef.current) return
        toast.error(getApiErrorMessage(error, '定位原消息失败'))
        return
      }
    }
    highlightTarget(target)
  }

  function quoteMessage(message: BotOpsMessage) {
    if (!message.message_id) {
      toast.warning('这条消息没有消息 ID，无法引用')
      return
    }
    composerRef.current?.setQuote(message)
  }

  function mentionMessage(message: BotOpsMessage) {
    const id = senderId(message)
    if (!id) return
    composerRef.current?.addMention({
      user_id: id,
      nickname: senderName(message),
      card: '',
      role: message.sender?.role || '',
    })
  }

  function requestRecall(message: BotOpsMessage) {
    if (!message.message_id) {
      toast.warning('这条消息没有消息 ID，无法撤回')
      return
    }
    if (!message.can_recall) {
      toast.warning('当前 Bot 无法撤回这条消息')
      return
    }
    setConfirm({ kind: 'recall', message })
  }

  async function openForward(seg: Extract<MsgSeg, { type: 'forward' }>, message?: BotOpsMessage) {
    const bot = selectedBot
    const forwardId = seg.id || message?.forward_id
    if (!bot || !forwardId) return
    const sessionKey = activeSessionRef.current?.key || ''
    setForward({
      open: true,
      loading: true,
      error: '',
      title: message ? `${senderName(message)} 的合并转发` : '合并转发',
      nodes: [],
    })
    try {
      const data = await botOpsApi.forward(bot.platform, bot.bot_id, forwardId)
      if (activeSessionRef.current?.key !== sessionKey) return
      setForward((current) => ({ ...current, loading: false, nodes: data.nodes || [] }))
    } catch (error) {
      if (activeSessionRef.current?.key !== sessionKey) return
      setForward((current) => ({
        ...current,
        loading: false,
        error: getApiErrorMessage(error, '读取合并转发失败'),
      }))
    }
  }

  const rowHandlersRef = useRef({ quoteMessage, mentionMessage, requestRecall, jumpReply, openForward, handleMediaLoad })
  rowHandlersRef.current = { quoteMessage, mentionMessage, requestRecall, jumpReply, openForward, handleMediaLoad }
  const rowHandlers = useMemo(() => ({
    onQuote: (message: BotOpsMessage) => rowHandlersRef.current.quoteMessage(message),
    onMention: (message: BotOpsMessage) => rowHandlersRef.current.mentionMessage(message),
    onRecall: (message: BotOpsMessage) => rowHandlersRef.current.requestRecall(message),
    onJumpReply: (message: BotOpsMessage) => rowHandlersRef.current.jumpReply(message),
    onOpenForward: (seg: Extract<MsgSeg, { type: 'forward' }>, message: BotOpsMessage) => {
      void rowHandlersRef.current.openForward(seg, message)
    },
    onMediaLoad: () => rowHandlersRef.current.handleMediaLoad(),
  }), [])

  const sessionHandlersRef = useRef({ openSession, togglePin, fetchSessions })
  sessionHandlersRef.current = { openSession, togglePin, fetchSessions }
  const sessionHandlers = useMemo(() => ({
    onSelect: (session: BotOpsSession) => { void sessionHandlersRef.current.openSession(session) },
    onTogglePin: (session: BotOpsSession) => sessionHandlersRef.current.togglePin(session),
    onLoadMore: () => { void sessionHandlersRef.current.fetchSessions('more') },
    onRetry: () => {
      sessionsCursorRef.current = null
      void sessionHandlersRef.current.fetchSessions('reset')
    },
  }), [])

  useEffect(() => {
    const content = messageContentRef.current
    if (!content) return
    const observer = new ResizeObserver(() => rowHandlersRef.current.handleMediaLoad())
    observer.observe(content)
    return () => observer.disconnect()
  }, [activeSession?.key])

  /* --------------------------------- 群成员 --------------------------------- */
  function memberCacheKey(): string {
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!session || !bot) return ''
    return `${bot.platform}:${bot.bot_id}:${session.target_id}`
  }

  async function loadMembers(force = false): Promise<BotOpsMember[]> {
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!session || !bot) throw new Error('请先选择会话')
    if (session.kind !== 'group') throw new Error('私聊没有群成员')
    const key = memberCacheKey()
    if (!force && membersKeyRef.current === key && membersRef.current.length > 0) {
      return membersRef.current
    }
    const data = await botOpsApi.members(bot.platform, bot.bot_id, session.target_id)
    if (memberCacheKey() !== key) return data.members
    membersKeyRef.current = key
    membersRef.current = data.members
    setMembers(data.members)
    return data.members
  }

  async function openMembersDialog() {
    const session = activeSessionRef.current
    if (!session || session.kind !== 'group') return
    setMembersOpen(true)
    setMembersLoading(true)
    setMembersError('')
    try {
      await loadMembers(true)
    } catch (error) {
      setMembersError(getApiErrorMessage(error, '加载群成员失败'))
    } finally {
      setMembersLoading(false)
    }
  }

  async function refreshMembers() {
    membersKeyRef.current = ''
    try {
      await loadMembers(true)
      setMembersError('')
    } catch (error) {
      setMembersError(getApiErrorMessage(error, '刷新群成员失败'))
    }
  }

  async function confirmMute() {
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!session || !bot || !muteMember) return
    setMuteBusy(true)
    try {
      await botOpsApi.action({
        platform: bot.platform,
        bot_id: bot.bot_id,
        action: 'ban',
        target_type: 'group',
        target_id: session.target_id,
        user_id: muteMember.user_id,
        duration: muteSeconds,
      })
      toast.success(muteSeconds > 0 ? '已设置禁言' : '已解除禁言')
      setMuteMember(null)
      await refreshMembers()
    } catch (error) {
      toast.error(getApiErrorMessage(error, '禁言失败'))
    } finally {
      setMuteBusy(false)
    }
  }

  async function runConfirm() {
    const current = confirm
    const session = activeSessionRef.current
    const bot = botRef.current
    if (!current || !session || !bot) return
    setActionBusy(true)
    try {
      if (current.kind === 'recall') {
        await botOpsApi.action({
          platform: bot.platform,
          bot_id: bot.bot_id,
          action: 'recall',
          target_type: session.kind,
          target_id: session.target_id,
          message_id: current.message.message_id || undefined,
        })
        toast.success('已撤回消息')
        setConfirm(null)
        await resyncChanges()
      } else if (current.kind === 'leave') {
        await botOpsApi.action({
          platform: bot.platform,
          bot_id: bot.bot_id,
          action: 'leave',
          target_type: 'group',
          target_id: session.target_id,
        })
        toast.success('已退出群聊')
        setConfirm(null)
        clearConversation()
        setSessions((items) => items.filter((item) => item.key !== session.key))
        sessionsCursorRef.current = null
        await fetchSessions('reset')
      } else if (current.kind === 'kick') {
        await botOpsApi.action({
          platform: bot.platform,
          bot_id: bot.bot_id,
          action: 'kick',
          target_type: 'group',
          target_id: session.target_id,
          user_id: current.member.user_id,
          reject: kickReject,
        })
        toast.success('已移出群成员')
        setConfirm(null)
        await refreshMembers()
      } else {
        const enabled = !wholeBanEnabled
        await botOpsApi.action({
          platform: bot.platform,
          bot_id: bot.bot_id,
          action: 'whole_ban',
          target_type: 'group',
          target_id: session.target_id,
          enabled,
        })
        setWholeBanEnabled(enabled)
        setConfirm(null)
        toast.success(enabled ? '已开启全员禁言' : '已解除全员禁言')
      }
    } catch (error) {
      toast.error(getApiErrorMessage(error, '操作失败'))
    } finally {
      setActionBusy(false)
    }
  }

  /* --------------------------------- 生命周期 -------------------------------- */
  useEffect(() => {
    disposedRef.current = false
    connectSocketRef.current()
    return () => {
      disposedRef.current = true
      if (reconnectTimerRef.current !== undefined) {
        window.clearTimeout(reconnectTimerRef.current)
        reconnectTimerRef.current = undefined
      }
      stopHeartbeat()
      const socket = socketRef.current
      socketRef.current = null
      socket?.close()
      messageAbortRef.current?.abort()
      olderAbortRef.current?.abort()
      sessionsAbortRef.current?.abort()
      if (highlightTimerRef.current !== undefined) window.clearTimeout(highlightTimerRef.current)
      if (mediaFrameRef.current) window.cancelAnimationFrame(mediaFrameRef.current)
    }
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => setAppliedSearch(search.trim()), 350)
    return () => window.clearTimeout(timer)
  }, [search])

  useEffect(() => {
    if (!selectedBotKey) {
      setSessions([])
      return
    }
    sessionsCursorRef.current = null
    sessionsHasMoreRef.current = false
    setSessionsHasMore(false)
    void fetchSessions('reset')
  }, [selectedBotKey, kindFilter, appliedSearch])

  useEffect(() => {
    if (!selectedBot && activeSessionRef.current) clearConversation()
  }, [selectedBot])

  const previousBotKeyRef = useRef('')
  useEffect(() => {
    const previous = previousBotKeyRef.current
    previousBotKeyRef.current = selectedBotKey
    if (previous && previous !== selectedBotKey) clearConversation()
  }, [selectedBotKey])

  async function loadBots() {
    setBotsLoading(true)
    setBotsError('')
    try {
      const data = await botOpsApi.bots()
      setBots(data.bots)
      setSelectedBotKey((current) => {
        if (current && data.bots.some((bot) => botKeyOf(bot) === current)) return current
        return data.bots[0] ? botKeyOf(data.bots[0]) : ''
      })
    } catch (error) {
      setBotsError(getApiErrorMessage(error, '加载在线 Bot 失败'))
    } finally {
      setBotsLoading(false)
    }
  }

  useEffect(() => {
    void loadBots()
  }, [])

  /* ---------------------------------- 渲染 ---------------------------------- */
  const capabilities = selectedBot?.capabilities
  const isGroup = activeSession?.kind === 'group'
  const connectionMeta = CONNECTION_META[connectionState]
  const memberMentionLoad = async () => loadMembers(false)

  let lastDivider = 0

  const confirmMeta = confirm
    ? confirm.kind === 'recall'
      ? {
          title: '撤回这条消息？',
          description: '撤回后消息会在聊天中消失，且无法恢复。',
          action: '撤回',
          danger: true,
        }
      : confirm.kind === 'leave'
        ? {
            title: `退出「${activeSession?.name || activeSession?.target_id || '当前群'}」？`,
            description: '退群后，Bot 将不再接收和发送该群消息，本地会话记录也会移除。',
            action: '退出群聊',
            danger: true,
          }
        : confirm.kind === 'kick'
          ? {
              title: `移出「${confirm.member.card || confirm.member.nickname || confirm.member.user_id}」？`,
              description: '该成员将立即离开本群。',
              action: '移出群聊',
              danger: true,
            }
          : {
              title: wholeBanEnabled ? '解除全员禁言？' : '开启全员禁言？',
              description: wholeBanEnabled
                ? '解除后所有成员可以正常发言。'
                : '开启后除管理员外所有成员将被禁言。',
              action: wholeBanEnabled ? '解除禁言' : '开启禁言',
              danger: false,
            }
    : null

  return (
    <Card className="page-fill -m-4 flex min-h-0 flex-col overflow-hidden !rounded-none !border-0 !shadow-none lg:flex-row">
      <div className="flex shrink-0 flex-col border-b border-border/50 p-2.5 lg:w-[310px] lg:min-h-0 lg:border-b-0 lg:border-r">
        <div className="mb-2 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-sm font-semibold">
            <Bot className="h-4 w-4 text-primary" />
            在线 Bot
            <Badge variant="secondary" className="px-1.5 py-0 text-2xs">
              {bots.length}
            </Badge>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            title="刷新在线 Bot"
            onClick={() => void loadBots()}
          >
            <RefreshCw className={cn('h-3.5 w-3.5', botsLoading && 'animate-spin')} />
          </Button>
        </div>

        {botsError && (
          <div className="mb-2 rounded-md bg-destructive/10 px-2 py-1.5 text-xs text-destructive">
            {botsError}
            <button type="button" className="ml-1 underline" onClick={() => void loadBots()}>
              重试
            </button>
          </div>
        )}

        <Select value={selectedBotKey} onValueChange={handleBotChange}>
          <SelectTrigger className="h-9">
            <SelectValue placeholder={botsLoading ? '正在加载 Bot…' : '选择 Bot'} />
          </SelectTrigger>
          <SelectContent>
            {bots.map((bot) => (
              <SelectItem key={botKeyOf(bot)} value={botKeyOf(bot)}>
                {bot.name ? `${bot.name} · ${bot.platform} · ${bot.bot_id}` : `${bot.platform} · ${bot.bot_id}`}
              </SelectItem>
            ))}
            {bots.length === 0 && !botsLoading && (
              <SelectItem value="__none__" disabled>
                当前没有在线 Bot
              </SelectItem>
            )}
          </SelectContent>
        </Select>

        {selectedBot && (
          <div className="mt-2 flex flex-wrap gap-1">
            {([
              ['send', '发消息'],
              ['file', '普通文件'],
              ['list_groups', '群列表'],
              ['leave', '退群'],
              ['manage', '禁言/踢人'],
              ['whole_ban', '全员禁言'],
              ['recall', '撤回'],
            ] as Array<[keyof BotOpsCapabilities, string]>).map(([key, label]) => {
              const enabled = capabilities?.[key]
              return (
                <Badge
                  key={key}
                  variant="outline"
                  className={cn(
                    'px-1.5 py-0 text-2xs font-normal',
                    enabled ? 'border-emerald-500/30 text-emerald-600' : 'text-muted-foreground opacity-60',
                  )}
                >
                  {label}
                  {enabled ? '' : ' ×'}
                </Badge>
              )
            })}
          </div>
        )}

        <div className="mt-3">
          <ToggleGroup
            type="single"
            value={kindFilter}
            onValueChange={(value) => {
              if (value) setKindFilter(value as BotOpsKindFilter)
            }}
            className="w-full justify-start"
          >
            <ToggleGroupItem value="all" className="h-9 flex-1 text-xs">
              全部
            </ToggleGroupItem>
            <ToggleGroupItem value="group" className="h-9 flex-1 text-xs">
              群聊
            </ToggleGroupItem>
            <ToggleGroupItem value="private" className="h-9 flex-1 text-xs">
              私聊
            </ToggleGroupItem>
          </ToggleGroup>
        </div>

        <div className="mt-2 flex items-center gap-1.5">
          <div className="relative min-w-0 flex-1">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') setAppliedSearch(search.trim())
              }}
              placeholder="搜索群名 / 昵称 / ID"
              className="h-9 pl-7 text-xs"
            />
          </div>
          <Button
            variant="outline"
            size="icon"
            className="h-9 w-9 shrink-0"
            title="刷新会话列表"
            disabled={!selectedBot || sessionsLoading}
            onClick={() => {
              sessionsCursorRef.current = null
              void fetchSessions('reset')
            }}
          >
            <RefreshCw className={cn('h-3.5 w-3.5', sessionsLoading && 'animate-spin')} />
          </Button>
        </div>

        <div className="mt-2 flex min-h-[320px] flex-col lg:min-h-0 lg:flex-1">
          <SessionList
            sessions={sessions}
            activeKey={activeSession?.key || ''}
            loading={sessionsLoading}
            loadingMore={sessionsLoadingMore}
            error={sessionsError}
            hasMore={sessionsHasMore}
            {...sessionHandlers}
          />
        </div>
      </div>

      <div className="flex h-[min(78dvh,780px)] min-h-[480px] min-w-0 flex-1 flex-col overflow-hidden lg:h-full lg:min-h-0">
        <div className="flex items-center justify-between gap-2 border-b border-border/50 px-2.5 py-1.5">
          <div className="flex min-w-0 items-center gap-2">
            <span className="flex items-center gap-1 text-sm font-semibold">
              <MessageSquare className="h-4 w-4 text-primary" />
              Bot 操作台
            </span>
            <Badge variant="outline" className={cn('px-1.5 py-0 text-2xs font-normal', connectionMeta.className)}>
              {connectionState === 'connected' ? (
                <Wifi className="mr-1 h-3 w-3" />
              ) : connectionState === 'auth' || connectionState === 'error' ? (
                <WifiOff className="mr-1 h-3 w-3" />
              ) : (
                <Loader2 className="mr-1 h-3 w-3 animate-spin" />
              )}
              {connectionMeta.label}
            </Badge>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {connectionState !== 'connected' && connectionState !== 'auth' && (
              <Button variant="outline" size="sm" className="h-7 text-xs" onClick={() => manualReconnectRef.current()}>
                重试连接
              </Button>
            )}
            {connectionState === 'auth' && (
              <Button variant="outline" size="sm" className="h-7 text-xs" onClick={() => clearToken()}>
                重新登录
              </Button>
            )}
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              title="刷新当前会话消息"
              disabled={!activeSession}
              onClick={() => {
                const session = activeSessionRef.current
                if (!session) return
                if (messagesRef.current.length === 0) void openSession(session, true)
                else void resyncChanges()
              }}
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>

        {!selectedBot ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-sm text-muted-foreground">
            <Bot className="h-8 w-8 opacity-40" />
            <p>{botsLoading ? '正在加载在线 Bot…' : '当前没有在线 Bot，请检查适配器连接。'}</p>
          </div>
        ) : !activeSession ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-sm text-muted-foreground">
            <MessageSquare className="h-8 w-8 opacity-40" />
            <p>从左侧选择一个会话查看消息</p>
            <p className="text-xs">支持群聊、私聊、搜索、置顶与 30 条分页</p>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 border-b border-border/60 px-3 py-2">
              <Avatar className="h-9 w-9 border border-border/40">
                {activeSession.avatar && <AvatarImage src={activeSession.avatar} alt={activeSession.name} />}
                <AvatarFallback className="text-xs">
                  {initialOf(activeSession.name, activeSession.target_id)}
                </AvatarFallback>
              </Avatar>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-semibold">
                    {activeSession.name || activeSession.target_id}
                  </span>
                  <Badge variant="outline" className="px-1 py-0 text-2xs font-normal">
                    {activeSession.kind === 'group' ? '群聊' : '私聊'}
                  </Badge>
                  {activeSession.pinned && (
                    <Badge variant="secondary" className="px-1 py-0 text-2xs font-normal">
                      已置顶
                    </Badge>
                  )}
                </div>
                <div className="truncate text-2xs text-muted-foreground">
                  {activeSession.target_id}
                  {activeSession.message_count ? ` · ${activeSession.message_count} 条记录` : ''}
                </div>
              </div>
              {isGroup && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-xs"
                    disabled={!selectedBot}
                    onClick={() => void openMembersDialog()}
                  >
                    <Users className="mr-1 h-3.5 w-3.5" />
                    群成员
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-xs"
                    disabled={!selectedBot || !capabilities?.whole_ban}
                    title={capabilities?.whole_ban ? undefined : '当前 Bot 不支持全员禁言'}
                    onClick={() => setConfirm({ kind: 'whole-ban' })}
                  >
                    {wholeBanEnabled ? (
                      <Volume2 className="mr-1 h-3.5 w-3.5" />
                    ) : (
                      <VolumeX className="mr-1 h-3.5 w-3.5" />
                    )}
                    {wholeBanEnabled ? '解除全员禁言' : '全员禁言'}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-xs text-destructive"
                    disabled={!selectedBot || !capabilities?.leave}
                    title={capabilities?.leave ? undefined : '当前 Bot 不支持退群'}
                    onClick={() => setConfirm({ kind: 'leave' })}
                  >
                    <DoorOpen className="mr-1 h-3.5 w-3.5" />
                    退群
                  </Button>
                </div>
              )}
            </div>

            <div className="relative flex min-h-0 flex-1 flex-col">
              <div
                ref={scrollRef}
                onScroll={handleScroll}
                onWheel={() => { autoScrollingRef.current = false }}
                onTouchStart={() => { autoScrollingRef.current = false }}
                onPointerDown={() => { autoScrollingRef.current = false }}
                className="botops-message-scroll min-h-0 flex-1 overflow-y-auto px-1 py-2"
              >
                <div ref={messageContentRef} className="w-full">
                  <div className="flex items-center justify-center py-1 text-2xs text-muted-foreground">
                    {loadingOlder ? (
                      <>
                        <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                        正在加载更早消息…
                      </>
                    ) : hasOlder ? (
                      <button type="button" className="underline-offset-2 hover:underline" onClick={() => void loadOlder()}>
                        加载更早消息
                      </button>
                    ) : messages.length > 0 ? (
                      '没有更早记录了'
                    ) : null}
                  </div>

                  {messagesError && (
                    <div className="mx-2 mb-2 flex items-center justify-between gap-2 rounded-md bg-destructive/10 px-2.5 py-1.5 text-xs text-destructive">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                        <span className="truncate">{messagesError}</span>
                      </span>
                      <button type="button" className="shrink-0 underline" onClick={retryMessages}>
                        重试
                      </button>
                    </div>
                  )}

                  {messagesLoading && messages.length === 0 && (
                    <div className="flex items-center justify-center py-10 text-sm text-muted-foreground">
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      正在加载消息…
                    </div>
                  )}

                  {!messagesLoading && !messagesError && messages.length === 0 && (
                    <div className="flex flex-col items-center justify-center gap-1 py-10 text-center text-sm text-muted-foreground">
                      <MessageSquare className="mb-1 h-7 w-7 opacity-40" />
                      <p>还没有记录到消息</p>
                      <p className="text-xs">先让对方发一条消息，或点击刷新核对历史。</p>
                    </div>
                  )}

                  {messages.map((message) => {
                    const ts = timestampOf(message)
                    const showDivider = ts > 0 && (!lastDivider || ts - lastDivider > 600)
                    if (showDivider) lastDivider = ts
                    return (
                      <Fragment key={message.id}>
                        {showDivider && (
                          <div className="my-2 text-center text-2xs text-muted-foreground">
                            {dividerLabel(ts)}
                          </div>
                        )}
                        <MessageRow
                          message={message}
                          bot={selectedBot}
                          isGroup={isGroup}
                          highlighted={highlightedId === message.id}
                          {...rowHandlers}
                        />
                      </Fragment>
                    )
                  })}
                </div>
              </div>

              {!pinned && (
                <Button
                  size="sm"
                  className="absolute bottom-3 right-4 z-10 h-7 rounded-full px-3 text-xs shadow-md"
                  onClick={scrollToBottom}
                >
                  <ArrowDown className="mr-1 h-3.5 w-3.5" />
                  {unread > 0 ? `${unread} 条新消息` : '回到最新'}
                </Button>
              )}
            </div>

            <div>
              <Composer
                key={activeSession.key}
                ref={composerRef}
                bot={selectedBot}
                isGroup={isGroup}
                target={targetOf(activeSession)}
                sendError={sendError}
                sendUnknown={sendUnknown}
                onSend={handleSend}
                loadMembers={memberMentionLoad}
              />
            </div>
          </>
        )}
      </div>

      {/* 群成员管理 */}
      <Dialog open={membersOpen} onOpenChange={setMembersOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>群成员</DialogTitle>
            <DialogDescription>
              {activeSession?.name || activeSession?.target_id} · 共 {members.length} 人
            </DialogDescription>
          </DialogHeader>
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>禁言与移出由平台和 Bot 权限最终校验。</span>
            <Button
              variant="outline"
              size="sm"
              className="h-7 text-xs"
              disabled={membersLoading}
              onClick={() => void refreshMembers()}
            >
              <RefreshCw className={cn('mr-1 h-3.5 w-3.5', membersLoading && 'animate-spin')} />
              刷新
            </Button>
          </div>
          {membersError && (
            <div className="rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">{membersError}</div>
          )}
          {membersLoading && members.length === 0 && (
            <div className="flex items-center justify-center py-8 text-sm text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              正在加载群成员…
            </div>
          )}
          {!membersLoading && !membersError && members.length === 0 && (
            <p className="py-6 text-center text-sm text-muted-foreground">没有读取到群成员</p>
          )}
          <div className="max-h-[55vh] space-y-1 overflow-y-auto">
            {members.map((member) => (
              <div
                key={member.user_id}
                className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted/60"
              >
                <Avatar className="h-7 w-7">
                  <AvatarFallback className="text-2xs">
                    {initialOf(member.card || member.nickname, member.user_id)}
                  </AvatarFallback>
                </Avatar>
                <div className="min-w-0 flex-1">
                  <div className="truncate">
                    {member.card || member.nickname || member.user_id}
                    {member.role && (
                      <span className="ml-1.5 text-2xs text-muted-foreground">
                        {ROLE_LABELS[member.role] || member.role}
                      </span>
                    )}
                  </div>
                  <div className="text-2xs text-muted-foreground">{member.user_id}</div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    disabled={!capabilities?.manage}
                    title={capabilities?.manage ? undefined : '当前 Bot 不支持禁言'}
                    onClick={() => {
                      setMuteMember(member)
                      setMuteSeconds(600)
                    }}
                  >
                    <VolumeX className="mr-1 h-3.5 w-3.5" />
                    禁言
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs text-destructive"
                    disabled={!capabilities?.manage}
                    title={capabilities?.manage ? undefined : '当前 Bot 不支持踢人'}
                    onClick={() => {
                      setKickReject(false)
                      setConfirm({ kind: 'kick', member })
                    }}
                  >
                    <UserMinus className="mr-1 h-3.5 w-3.5" />
                    移出
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </DialogContent>
      </Dialog>

      {/* 禁言时长 */}
      <Dialog open={!!muteMember} onOpenChange={(open) => !open && setMuteMember(null)}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>禁言成员</DialogTitle>
            <DialogDescription>
              {muteMember?.card || muteMember?.nickname || muteMember?.user_id}
            </DialogDescription>
          </DialogHeader>
          <div className="grid grid-cols-3 gap-2">
            {MUTE_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                className={cn(
                  'rounded-md border px-2 py-2 text-sm transition-colors',
                  muteSeconds === option.value
                    ? 'border-primary bg-primary/10 text-primary'
                    : 'border-border/60 hover:bg-muted/60',
                )}
                onClick={() => setMuteSeconds(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">解除禁言请选择「解除」。</p>
          <div className="flex justify-end gap-2">
            <Button variant="outline" size="sm" disabled={muteBusy} onClick={() => setMuteMember(null)}>
              取消
            </Button>
            <Button size="sm" disabled={muteBusy} onClick={() => void confirmMute()}>
              {muteBusy && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
              确定
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* 危险操作确认 */}
      <AlertDialog
        open={!!confirm}
        onOpenChange={(open) => {
          if (!open && !actionBusy) setConfirm(null)
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{confirmMeta?.title || '确认操作'}</AlertDialogTitle>
            <AlertDialogDescription>{confirmMeta?.description || ''}</AlertDialogDescription>
          </AlertDialogHeader>
          {confirm?.kind === 'kick' && (
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={kickReject} onCheckedChange={(value) => setKickReject(value === true)} />
              同时拒绝该成员的加群申请
            </label>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={actionBusy}>取消</AlertDialogCancel>
            <Button
              variant={confirmMeta?.danger ? 'destructive' : 'default'}
              disabled={actionBusy}
              onClick={() => void runConfirm()}
            >
              {actionBusy && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
              {confirmMeta?.action || '确认'}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* 合并转发详情 */}
      <Dialog
        open={forward.open}
        onOpenChange={(open) => setForward((state) => ({ ...state, open }))}
      >
        <DialogContent className="max-w-2xl gap-0 overflow-hidden p-0 sm:p-0">
          <DialogHeader className="border-b px-5 py-4">
            <DialogTitle>{forward.title || '聊天记录'}</DialogTitle>
            <DialogDescription>{forward.nodes.length} 条聊天记录</DialogDescription>
          </DialogHeader>
          {forward.loading && (
            <div className="flex items-center justify-center py-8 text-sm text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              正在读取合并转发…
            </div>
          )}
          {forward.error && !forward.loading && (
            <div className="rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">{forward.error}</div>
          )}
          {!forward.loading && !forward.error && forward.nodes.length === 0 && (
            <p className="py-6 text-center text-sm text-muted-foreground">转发内容为空或无法展开</p>
          )}
          <div className="max-h-[65dvh] space-y-5 overflow-y-auto bg-muted/30 px-4 py-5">
            {forward.nodes.map((node, index) => {
              const name = node.name || node.user_id || '未知用户'
              return (
                <div key={index} className="flex items-start gap-2.5">
                  <ForwardAvatar
                    name={name}
                    userId={typeof node.user_id === 'string' ? node.user_id : undefined}
                    avatar={typeof node.avatar === 'string' ? node.avatar : undefined}
                    className="mt-0.5 h-8 w-8"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="mb-1 text-xs text-muted-foreground">{name}</div>
                    <div className="w-fit max-w-full rounded-xl bg-card px-3 py-2 text-sm leading-relaxed">
                      {node.segments?.length ? node.segments.map((part, index) => <SegmentView key={index} seg={part}
                          onOpenForward={(segment) => void openForward(segment)} />)
                        : node.text && <p className="whitespace-pre-wrap break-words">{node.text}</p>}
                      {!node.segments?.length && (node.media || []).length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-2">
                          {(node.media || []).map((media, mediaIndex) => {
                            const type = media.type || 'image'
                            const display = media.src
                            const full = media.src
                            if (!display) return null
                            if (type === 'video') {
                              return (
                                <video
                                  key={mediaIndex}
                                  src={full}
                                  controls
                                  preload="none"
                                  className="max-h-[260px] max-w-full rounded-md bg-black"
                                />
                              )
                            }
                            if (type === 'voice') {
                              return <audio key={mediaIndex} src={full} controls preload="none" className="h-9 max-w-[240px]" />
                            }
                            return (
                              <a key={mediaIndex} href={full} target="_blank" rel="noopener noreferrer">
                                <img
                                  src={display}
                                  alt="转发图片"
                                  loading="lazy"
                                  className="max-h-[220px] max-w-[220px] rounded-md border border-border/40 object-contain"
                                  onError={(event) => {
                                    event.currentTarget.style.display = 'none'
                                  }}
                                />
                              </a>
                            )
                          })}
                        </div>
                      )}
                      {(node.forwards || []).length > 0 && (
                        <p className="mt-1 text-2xs text-muted-foreground">
                          含 {node.forwards?.length} 个嵌套转发，仅显示当前层内容
                        </p>
                      )}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
