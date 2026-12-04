<!-- -*- coding: utf-8 -*- -->
<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { Microphone, Picture, Top, User, VideoCamera } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox, type UploadFile } from 'element-plus'
import {
  botOpsApi,
  type ActionPayload,
  type BotOpsBot,
  type BotOpsMember,
  type BotOpsMessage,
  type BotOpsMedia,
  type BotOpsMention,
  type BotOpsForwardNode,
} from '@/api/botops'

type Mode = 'group' | 'private'
interface Target {
  id: string
  name: string
  lastSeen: number
  pinned: boolean
}

const bots = ref<BotOpsBot[]>([])
const selectedKey = ref('')
const mode = ref<Mode>('group')
const groups = ref<Target[]>([])
const privates = ref<Target[]>([])
const filterText = ref('')
const selectedTargetId = ref('')
const manualTarget = ref('')
const messages = ref<BotOpsMessage[]>([])
const members = ref<BotOpsMember[]>([])
const membersVisible = ref(false)
type MediaKind = 'image' | 'video' | 'voice'
interface Attachment {
  kind: MediaKind
  data: string
  name: string
}

interface ChatRecordAttachment {
  kind: string
  name: string
  url: string
}

interface ChatRecordQuote {
  kind: string
  text: string
}

interface ChatRecordNode {
  index: number
  sender: string
  user_id?: string
  text: string
  attachments: ChatRecordAttachment[]
  quotes: ChatRecordQuote[]
}

interface CachedConversation {
  messages: BotOpsMessage[]
  scrollTop: number
}

const conversationCache = new Map<string, CachedConversation>()
const CACHE_LIMIT = 10

const draft = ref('')
const attachments = ref<Attachment[]>([])
const sending = ref(false)
const targetsLoading = ref(false)
const messagesLoading = ref(false)
const membersLoading = ref(false)
const wholeBan = ref(false)
const muteVisible = ref(false)
const muteTarget = ref<BotOpsMember | null>(null)
const muteSeconds = ref(600)
const messageBox = ref<HTMLElement>()
const highlightedId = ref<number | null>(null)
const pinnedToBottom = ref(true)
const mentions = ref<BotOpsMention[]>([])
const quote = ref<BotOpsMessage | null>(null)
const mentionVisible = ref(false)
const mentionFilter = ref('')
const recordVisible = ref(false)
const recordLoading = ref(false)
const recordTitle = ref('群聊的聊天记录')
const recordNodes = ref<ChatRecordNode[]>([])

const CAP_ENTRIES = [
  { key: 'send', label: '发消息' },
  { key: 'list_groups', label: '群列表' },
  { key: 'leave', label: '退群' },
  { key: 'manage', label: '禁言/踢人' },
  { key: 'whole_ban', label: '全员禁言' },
  { key: 'recall', label: '撤回' },
] as const
const ROLE_LABELS: Record<string, string> = { owner: '群主', admin: '管理员', member: '成员' }
const MEDIA_LABELS: Record<MediaKind, string> = { image: '图片', video: '视频', voice: '语音' }
const MUTE_OPTIONS = [
  { label: '解除', value: 0 },
  { label: '10 分钟', value: 600 },
  { label: '1 小时', value: 3600 },
  { label: '1 天', value: 86400 },
  { label: '7 天', value: 604800 },
  { label: '30 天', value: 2592000 },
]
const CONFIRM_CLASS = 'botops-confirm'

let socket: WebSocket | null = null
let reconnectTimer: ReturnType<typeof setTimeout> | null = null
let reconnectDelay = 1000
let disposed = false

const keyOf = (bot: BotOpsBot) => `${bot.platform}:${bot.bot_id}`
const currentBot = computed(() => bots.value.find((bot) => keyOf(bot) === selectedKey.value))
const caps = computed(() => currentBot.value?.capabilities)
const targets = computed(() => (mode.value === 'group' ? groups.value : privates.value))
const selectedTarget = computed(() => targets.value.find((item) => item.id === selectedTargetId.value))
const filteredTargets = computed(() => {
  const keyword = filterText.value.trim().toLowerCase()
  const list = keyword
    ? targets.value.filter(
        (item) => item.id.toLowerCase().includes(keyword) || item.name.toLowerCase().includes(keyword),
      )
    : [...targets.value]
  return list.sort((left, right) => Number(right.pinned) - Number(left.pinned))
})
const canSend = computed(
  () =>
    !!selectedTargetId.value &&
    !sending.value &&
    (!!draft.value.trim() || attachments.value.length > 0 || mentions.value.length > 0 || quote.value !== null),
)
const isGroup = computed(() => mode.value === 'group')
const mentionedIds = computed(() => new Set(mentions.value.map((item) => item.user_id)))
const filteredMembers = computed(() => {
  const keyword = mentionFilter.value.trim().toLowerCase()
  if (!keyword) return members.value
  return members.value.filter((item) => {
    const name = (item.card || item.nickname || '').toLowerCase()
    return name.includes(keyword) || item.user_id.includes(keyword)
  })
})

function errorText(error: unknown, fallback: string) {
  const code = (error as { code?: string })?.code
  if (code === 'ECONNABORTED' || code === 'ETIMEDOUT') {
    return '发送超时，服务器可能仍在处理，请稍后刷新查看'
  }
  const detail = (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}

function formatTime(timestamp: number) {
  if (!timestamp) return ''
  return new Date(timestamp * 1000).toLocaleString('zh-CN', {
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function openImage(source: string) {
  window.open(source, '_blank', 'noopener')
}

function onImageError(item: BotOpsMedia) {
  if (item.thumb && item.thumb !== item.src) {
    item.thumb = undefined
    return
  }
  item.src = ''
}

async function scrollBottom() {
  pinnedToBottom.value = true
  await nextTick()
  if (messageBox.value) messageBox.value.scrollTop = messageBox.value.scrollHeight
}

function nearBottom() {
  const element = messageBox.value
  return !element || element.scrollHeight - element.scrollTop - element.clientHeight < 80
}

function updatePinned() {
  pinnedToBottom.value = nearBottom()
}

function scrollBottomIfPinned() {
  // 懒加载的图片/视频加载完时，只有原本就在底部才跟随；看历史时不能抢滚动位置。
  if (pinnedToBottom.value) void scrollBottom()
}

function appendMessage(item: BotOpsMessage) {
  const duplicated = messages.value.some(
    (message) => (item.message_id && message.message_id === item.message_id) || message.id === item.id,
  )
  if (duplicated) return
  const stick = nearBottom()
  pinnedToBottom.value = stick
  messages.value.push(item)
  if (messages.value.length > 100) messages.value.splice(0, messages.value.length - 100)
  if (stick) void scrollBottom()
}

function scheduleReconnect() {
  if (disposed || reconnectTimer) return
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null
    connectSocket()
  }, reconnectDelay)
  reconnectDelay = Math.min(reconnectDelay * 2, 10000)
}

function subscribeConversation() {
  if (!socket || socket.readyState !== WebSocket.OPEN) return
  const bot = currentBot.value
  if (!bot || !selectedTargetId.value) return
  const last = messages.value.length ? messages.value[messages.value.length - 1]!.id : 0
  socket.send(
    JSON.stringify({
      action: 'subscribe',
      platform: bot.platform,
      bot_id: bot.bot_id,
      kind: mode.value,
      target_id: selectedTargetId.value,
      after_id: last,
    }),
  )
}

function unsubscribeConversation() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ action: 'unsubscribe' }))
}

function connectSocket() {
  if (disposed) return
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return
  const ws = new WebSocket(botOpsApi.wsUrl())
  socket = ws
  ws.onopen = () => {
    reconnectDelay = 1000
    subscribeConversation()
  }
  ws.onmessage = (event) => {
    try {
      const payload = JSON.parse(event.data) as {
        type?: string
        kind?: string
        target_id?: string
        data?: BotOpsMessage
      }
      if (payload.type !== 'message' || !payload.data) return
      if (payload.kind !== mode.value || payload.target_id !== selectedTargetId.value) return
      appendMessage(payload.data)
    } catch {
      // 忽略无法解析的帧
    }
  }
  ws.onerror = () => ws.close()
  ws.onclose = () => {
    if (socket === ws) socket = null
    scheduleReconnect()
  }
}

function closeSocket() {
  disposed = true
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  socket?.close()
  socket = null
}

function cacheKey() {
  const bot = currentBot.value
  if (!bot || !selectedTargetId.value) return ''
  return `${bot.platform}:${bot.bot_id}:${mode.value}:${selectedTargetId.value}`
}

function saveCache() {
  const key = cacheKey()
  if (!key) return
  const previous = conversationCache.get(key)
  conversationCache.delete(key)
  conversationCache.set(key, {
    messages: messages.value,
    scrollTop: messageBox.value?.scrollTop ?? previous?.scrollTop ?? 0,
  })
  while (conversationCache.size > CACHE_LIMIT) {
    const oldest = conversationCache.keys().next().value
    if (oldest === undefined) break
    conversationCache.delete(oldest)
  }
}

async function syncMessages() {
  const bot = currentBot.value
  const target = selectedTargetId.value
  if (!bot || !target) return
  try {
    const data = await botOpsApi.messages(bot.platform, bot.bot_id, target, mode.value, 80)
    const fetched = [...data.items].reverse()
    const byKey = new Map(fetched.map((item) => [item.message_id || item.id, item]))
    const merged = messages.value.map((item) => byKey.get(item.message_id || item.id) ?? item)
    const known = new Set(merged.map((item) => item.message_id || item.id))
    for (const item of fetched) {
      if (!known.has(item.message_id || item.id)) merged.push(item)
    }
    merged.sort((left, right) => left.id - right.id)
    messages.value = merged.slice(-100)
    saveCache()
  } catch {
    // 后台同步失败不打扰当前界面，SSE 和手动刷新仍可用
  }
}

function initialOf(name: string, id: string) {
  const text = (name || id || '?').trim()
  const cleaned = text.replace(/^[^\p{L}\p{N}]+/u, '')
  return (cleaned || text).slice(0, 1).toUpperCase()
}

function userAvatar(platform: string, botId: string, userId: string) {
  if (!userId) return ''
  if (platform === 'qq') return `https://q.qlogo.cn/qqapp/${botId}/${userId}/100`
  if (platform.startsWith('onebot')) return `https://q1.qlogo.cn/g?b=qq&nk=${userId}&s=100`
  return ''
}

function avatarFor(message: BotOpsMessage) {
  const bot = currentBot.value
  if (!bot) return ''
  if (message.direction === 'out') return bot.avatar
  return userAvatar(bot.platform, bot.bot_id, message.user_id)
}

function canRecall(message: BotOpsMessage) {
  // 后端按客户端当前发送缓存判断，旧进程发出的消息不会再显示撤回。
  return message.can_recall
}

function targetAvatar(target?: Target) {
  const bot = currentBot.value
  if (!bot || !target) return ''
  if (mode.value === 'private') return userAvatar(bot.platform, bot.bot_id, target.id)
  // QQ 官方群没有群头像接口，只能用群名首字；OneBot 群号可以拼 QQ 群头像。
  if (bot.platform.startsWith('onebot')) return `https://p.qlogo.cn/gh/${target.id}/${target.id}/100`
  return ''
}

function isPinned(target: Target) {
  return target.pinned
}

async function togglePin(target: Target) {
  const bot = currentBot.value
  if (!bot) return
  const next = !target.pinned
  try {
    await botOpsApi.pin({
      platform: bot.platform,
      bot_id: bot.bot_id,
      target_type: mode.value,
      target_id: target.id,
      pinned: next,
    })
    target.pinned = next
    ElMessage.success(next ? '已置顶' : '已取消置顶')
  } catch (error) {
    ElMessage.error(errorText(error, '置顶失败'))
  }
}

function memberAvatar(member: BotOpsMember | null) {
  const bot = currentBot.value
  if (!bot || !member) return ''
  return userAvatar(bot.platform, bot.bot_id, member.user_id)
}

async function loadBots() {
  try {
    const data = await botOpsApi.bots()
    bots.value = data.bots
    if (!bots.value.length) {
      selectedKey.value = ''
      return
    }
    if (!bots.value.some((bot) => keyOf(bot) === selectedKey.value)) {
      selectedKey.value = keyOf(bots.value[0]!)
    }
    await loadTargets()
  } catch (error) {
    ElMessage.error(errorText(error, '加载在线 Bot 失败'))
  }
}

async function loadTargets() {
  const bot = currentBot.value
  if (!bot) return
  targetsLoading.value = true
  try {
    if (mode.value === 'group') {
      const data = await botOpsApi.groups(bot.platform, bot.bot_id)
      groups.value = data.groups.map((item) => ({
        id: item.group_id,
        name: item.name,
        lastSeen: item.last_seen,
        pinned: item.pinned ?? false,
      }))
    } else {
      const data = await botOpsApi.privates(bot.platform, bot.bot_id)
      privates.value = data.privates.map((item) => ({
        id: item.user_id,
        name: item.name,
        lastSeen: item.last_seen,
        pinned: item.pinned ?? false,
      }))
    }
  } catch (error) {
    ElMessage.error(errorText(error, '加载会话列表失败'))
  } finally {
    targetsLoading.value = false
  }
}

async function loadMessages(silent = false) {
  const bot = currentBot.value
  if (!bot || !selectedTargetId.value) return
  if (!silent) messagesLoading.value = true
  try {
    const data = await botOpsApi.messages(
      bot.platform,
      bot.bot_id,
      selectedTargetId.value,
      mode.value,
      80,
    )
    messages.value = [...data.items].reverse()
    await scrollBottom()
    saveCache()
  } catch (error) {
    if (!silent) ElMessage.error(errorText(error, '加载消息失败'))
  } finally {
    if (!silent) messagesLoading.value = false
  }
}

async function selectTarget(target: Target) {
  saveCache()
  unsubscribeConversation()
  selectedTargetId.value = target.id
  manualTarget.value = ''
  wholeBan.value = false
  mentions.value = []
  quote.value = null
  members.value = []
  const cached = conversationCache.get(cacheKey())
  if (cached) {
    messages.value = cached.messages
    await nextTick()
    if (messageBox.value) messageBox.value.scrollTop = cached.scrollTop
    updatePinned()
    subscribeConversation()
    void syncMessages()
    return
  }
  messages.value = []
  await loadMessages()
  subscribeConversation()
}

async function onModeChange() {
  saveCache()
  unsubscribeConversation()
  selectedTargetId.value = ''
  messages.value = []
  wholeBan.value = false
  filterText.value = ''
  mentions.value = []
  quote.value = null
  members.value = []
  await loadTargets()
}

async function onBotChange() {
  saveCache()
  unsubscribeConversation()
  selectedTargetId.value = ''
  messages.value = []
  groups.value = []
  privates.value = []
  wholeBan.value = false
  mentions.value = []
  quote.value = null
  members.value = []
  await loadTargets()
}

async function selectManualTarget() {
  const value = manualTarget.value.trim()
  if (!value) return
  const list = mode.value === 'group' ? groups : privates
  if (!list.value.some((item) => item.id === value)) {
    list.value = [{ id: value, name: '', lastSeen: 0, pinned: false }, ...list.value]
  }
  await selectTarget({ id: value, name: '', lastSeen: 0, pinned: false })
}

function pickMedia(file: UploadFile, kind: MediaKind) {
  const raw = file.raw
  if (!raw) return
  const count = attachments.value.filter((item) => item.kind === kind).length
  const limits = { image: [3, 32], video: [1, 30], voice: [1, 10] } as const
  const [maxCount, maxMb] = limits[kind]
  if (count >= maxCount) {
    ElMessage.warning(`最多发送 ${maxCount} 个${MEDIA_LABELS[kind]}`)
    return
  }
  if (raw.size > maxMb * 1024 * 1024) {
    ElMessage.warning(`单个${MEDIA_LABELS[kind]}不能超过 ${maxMb}MB`)
    return
  }
  const reader = new FileReader()
  reader.onload = () => {
    if (typeof reader.result !== 'string') return
    attachments.value.push({ kind, data: reader.result, name: file.name })
  }
  reader.readAsDataURL(raw)
}

function pickImage(file: UploadFile) {
  pickMedia(file, 'image')
}

function pickVideo(file: UploadFile) {
  pickMedia(file, 'video')
}

function pickVoice(file: UploadFile) {
  pickMedia(file, 'voice')
}

function removeAttachment(index: number) {
  attachments.value.splice(index, 1)
}

function isChatRecord(message: BotOpsMessage) {
  return message.chat_record === true
}

function chatRecordTitle(message: BotOpsMessage) {
  const first = (message.text || '').split(/\r?\n/, 1)[0]?.trim() || ''
  return /^\[[^\]]*的聊天记录\]$/.test(first) ? first : '[聊天记录]'
}

function chatRecordCount(message: BotOpsMessage) {
  return ((message.text || '').match(/^=== 消息 \d+ ===$/gm) || []).length
}

function parseChatRecord(text: string): ChatRecordNode[] {
  const nodes: ChatRecordNode[] = []
  let current: ChatRecordNode | null = null
  let quote: ChatRecordQuote | null = null
  let inQuote = false
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trimEnd()
    const header = line.match(/^=== 消息 (\d+) ===$/)
    if (header) {
      current = { index: Number(header[1]), sender: '', text: '', attachments: [], quotes: [] }
      nodes.push(current)
      quote = null
      inQuote = false
      continue
    }
    if (!current) continue
    const trimmed = line.trim()
    if (trimmed === '[关联消息]' || /^--- 第\d+条 ---$/.test(trimmed)) {
      inQuote = true
      quote = null
      continue
    }
    const content = line.match(/^\s*\[消息内容\]\s*(.*)$/)
    if (content) {
      if (inQuote) {
        quote = { kind: '', text: content[1] }
        current.quotes.push(quote)
      } else {
        current.text = [current.text, content[1]].filter(Boolean).join('\n')
      }
      continue
    }
    const sender = line.match(/^\s*\[发送者\]\s*(.*)$/)
    if (sender) {
      current.sender = sender[1]
      continue
    }
    const kind = line.match(/^\s*\[消息类型\]\s*(.*)$/)
    if (kind) {
      if (inQuote && quote) {
        quote.kind = kind[1]
      } else {
        current.text = [current.text, `[${kind[1]}]`].filter(Boolean).join('\n')
      }
      continue
    }
    const attachment = line.match(
      /^\s*\[附件\d+\]\s*类型:(\S+)\s+文件名:(\S+)\s+尺寸:(\S+)\s+大小:(\S+)\s+URL:(\S+)/,
    )
    if (attachment) {
      current.attachments.push({ kind: attachment[1], name: attachment[2], url: attachment[5] })
      continue
    }
    if (!trimmed) continue
    if (inQuote && quote) quote.text = [quote.text, trimmed].filter(Boolean).join('\n')
    else current.text = [current.text, trimmed].filter(Boolean).join('\n')
  }
  return nodes
}

function nodesFromForward(nodes: BotOpsForwardNode[]): ChatRecordNode[] {
  return nodes.map((node, index) => ({
    index: index + 1,
    sender: node.name || node.user_id || '未知用户',
    user_id: node.user_id || '',
    text: node.text || '',
    attachments: (node.media || [])
      .filter((item) => /^https?:/i.test(item.src))
      .map((item) => ({
        kind: item.type === 'video' ? '视频' : item.type === 'voice' ? '语音' : '图片',
        name: '',
        url: item.src,
      })),
    quotes: [],
  }))
}

function recordAvatar(node: ChatRecordNode) {
  const bot = currentBot.value
  if (!bot || !node.user_id) return ''
  return userAvatar(bot.platform, bot.bot_id, node.user_id)
}

async function resolveRecordSenders() {
  const bot = currentBot.value
  if (!isGroup.value || !bot || bot.platform === 'qq') return
  if (recordNodes.value.every((node) => node.user_id)) return
  await loadMembers()
  const byName = new Map<string, BotOpsMember>()
  for (const member of members.value) {
    if (member.card) byName.set(member.card, member)
    if (member.nickname) byName.set(member.nickname, member)
  }
  for (const node of recordNodes.value) {
    if (node.user_id) continue
    const member = byName.get(node.sender)
    if (member) node.user_id = member.user_id
  }
}

async function openChatRecord(message: BotOpsMessage) {
  recordTitle.value = `${message.user_name || message.user_id} 的聊天记录`
  recordNodes.value = []
  recordVisible.value = true
  recordLoading.value = true
  try {
    if (message.forward_id) {
      const bot = currentBot.value
      if (!bot) return
      const data = await botOpsApi.forward(bot.platform, bot.bot_id, message.forward_id)
      recordNodes.value = nodesFromForward(data.nodes)
    } else {
      recordNodes.value = parseChatRecord(message.text || '')
    }
    await resolveRecordSenders()
  } catch (error) {
    ElMessage.error(errorText(error, '读取聊天记录失败'))
  } finally {
    recordLoading.value = false
  }
}

function recordImageUrl(url: string) {
  return botOpsApi.proxyUrl(url, true)
}

function openRecordImage(url: string) {
  window.open(botOpsApi.proxyUrl(url), '_blank', 'noopener')
}

function onRecordImageError(event: Event) {
  const image = event.target as HTMLImageElement
  image.style.display = 'none'
}

function previewOf(message: BotOpsMessage) {
  if (isChatRecord(message)) return chatRecordTitle(message)
  if (message.text) {
    const text = message.text.replace(/\s+/g, ' ').trim()
    return text.length > 60 ? `${text.slice(0, 60)}…` : text
  }
  const first = message.media?.[0]
  if (first) return `[${MEDIA_LABELS[first.type]}]`
  if (message.forward) return '[合并转发]'
  if (message.images) return '[图片]'
  return '[消息]'
}

function quotedMessage(message: BotOpsMessage) {
  const index = message.reply?.index
  if (index) {
    const byIndex = messages.value.find((item) => item.msg_idx && item.msg_idx === index)
    if (byIndex) return byIndex
  }
  const id = message.reply?.message_id
  if (!id) return null
  return messages.value.find((item) => item.message_id === id) || null
}

function quotedName(message: BotOpsMessage) {
  return quotedMessage(message)?.user_name || message.reply?.user_name || '原消息'
}

function quotedPreview(message: BotOpsMessage) {
  const target = quotedMessage(message)
  if (target) return previewOf(target)
  return message.reply?.text || '引用了一条消息'
}

async function jumpToQuote(message: BotOpsMessage) {
  const target = quotedMessage(message)
  if (!target) {
    ElMessage.info('原消息不在当前记录中')
    return
  }
  await nextTick()
  const element = messageBox.value?.querySelector<HTMLElement>(
    `[data-message-id="${target.id}"]`,
  )
  if (!element) {
    ElMessage.info('原消息不在当前记录中')
    return
  }
  element.scrollIntoView({ block: 'center', behavior: 'smooth' })
  highlightedId.value = target.id
  window.setTimeout(() => {
    if (highlightedId.value === target.id) highlightedId.value = null
  }, 1600)
}

function fallbackLabel(message: BotOpsMessage) {
  if (message.images) return '[图片]'
  if (message.reply) return '[引用消息]'
  if (message.mentions?.length) return '[提及消息]'
  return '[媒体消息]'
}

function startQuote(message: BotOpsMessage) {
  quote.value = message
}

function mentionSender(message: BotOpsMessage) {
  if (!isGroup.value || message.direction !== 'in' || !message.user_id) return
  if (mentionedIds.value.has(message.user_id)) {
    ElMessage.info('已经 @ 过这个成员了')
    return
  }
  if (mentions.value.length >= 10) {
    ElMessage.warning('一次最多 @ 10 人')
    return
  }
  const name = message.user_name || message.user_id
  mentions.value.push({ user_id: message.user_id, name })
  ElMessage.success(`已添加 @${name}`)
}

function clearQuote() {
  quote.value = null
}

async function openMentions() {
  if (!isGroup.value) return
  mentionVisible.value = true
  mentionFilter.value = ''
  await loadMembers()
}

function addMention(member: BotOpsMember) {
  if (mentionedIds.value.has(member.user_id)) return
  if (mentions.value.length >= 10) {
    ElMessage.warning('一次最多 @ 10 人')
    return
  }
  mentions.value.push({
    user_id: member.user_id,
    name: member.card || member.nickname || member.user_id,
  })
}

function removeMention(index: number) {
  mentions.value.splice(index, 1)
}

function resetComposer() {
  draft.value = ''
  attachments.value = []
  mentions.value = []
  quote.value = null
}

async function send() {
  const bot = currentBot.value
  if (!bot || !canSend.value) return
  sending.value = true
  try {
    const pick = (kind: MediaKind) => attachments.value.filter((item) => item.kind === kind)
    await botOpsApi.send({
      platform: bot.platform,
      bot_id: bot.bot_id,
      target_type: mode.value,
      target_id: selectedTargetId.value,
      text: draft.value.trim(),
      images: pick('image').map((item) => item.data),
      videos: pick('video').map((item) => ({ data: item.data, name: item.name })),
      voices: pick('voice').map((item) => ({ data: item.data, name: item.name })),
      mentions: mentions.value,
      reply_to: quote.value?.message_id || undefined,
    })
    resetComposer()
    ElMessage.success('已发送')
    await loadMessages(true)
  } catch (error) {
    ElMessage.error(errorText(error, '发送失败'))
  } finally {
    sending.value = false
  }
}

async function run(action: ActionPayload['action'], extra: Partial<ActionPayload> = {}) {
  const bot = currentBot.value
  if (!bot) return
  await botOpsApi.action({
    platform: bot.platform,
    bot_id: bot.bot_id,
    action,
    target_type: mode.value,
    target_id: selectedTargetId.value,
    ...extra,
  })
}

async function leaveGroup() {
  const label = selectedTarget.value?.name || selectedTargetId.value
  try {
    await ElMessageBox.confirm(
      `退出后，${currentBot.value?.bot_id} 将不再接收和发送该群的消息。`,
      `退出「${label}」？`,
      {
        type: 'warning',
        customClass: CONFIRM_CLASS,
        confirmButtonText: '退出群聊',
        cancelButtonText: '取消',
        distinguishCancelAndClose: true,
      },
    )
    await run('leave')
    ElMessage.success('已退群')
    selectedTargetId.value = ''
    messages.value = []
    await loadTargets()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, '退群失败'))
  }
}

async function toggleWholeBan() {
  try {
    await run('whole_ban', { enabled: !wholeBan.value })
    wholeBan.value = !wholeBan.value
    ElMessage.success(wholeBan.value ? '已开启全员禁言' : '已解除全员禁言')
  } catch (error) {
    ElMessage.error(errorText(error, '操作失败'))
  }
}

async function recall(message: BotOpsMessage) {
  if (!message.message_id) {
    ElMessage.warning('这条消息没有消息 ID，无法撤回')
    return
  }
  try {
    await ElMessageBox.confirm('撤回后，这条消息会在群里消失。', '撤回这条消息？', {
      type: 'warning',
      customClass: CONFIRM_CLASS,
      confirmButtonText: '撤回',
      cancelButtonText: '取消',
      distinguishCancelAndClose: true,
    })
    await run('recall', { message_id: message.message_id })
    ElMessage.success('已撤回')
    await loadMessages(true)
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, '撤回失败'))
  }
}

async function openMembers() {
  membersVisible.value = true
  await loadMembers()
}

async function loadMembers() {
  const bot = currentBot.value
  if (!bot || !selectedTargetId.value || mode.value !== 'group') return
  membersLoading.value = true
  try {
    const data = await botOpsApi.members(bot.platform, bot.bot_id, selectedTargetId.value)
    members.value = data.members
  } catch (error) {
    ElMessage.error(errorText(error, '加载群成员失败'))
  } finally {
    membersLoading.value = false
  }
}

function mute(member: BotOpsMember) {
  muteTarget.value = member
  muteSeconds.value = 600
  muteVisible.value = true
}

async function confirmMute() {
  if (!muteTarget.value) return
  try {
    await run('ban', { user_id: muteTarget.value.user_id, duration: muteSeconds.value })
    muteVisible.value = false
    ElMessage.success(muteSeconds.value ? '已设置禁言' : '已解除禁言')
  } catch (error) {
    ElMessage.error(errorText(error, '禁言失败'))
  }
}

async function kick(member: BotOpsMember) {
  try {
    await ElMessageBox.confirm(
      '移出后，该成员将离开本群。',
      `移出「${member.nickname || member.card || member.user_id}」？`,
      {
        type: 'warning',
        customClass: CONFIRM_CLASS,
        confirmButtonText: '移出群聊',
        cancelButtonText: '取消',
        distinguishCancelAndClose: true,
      },
    )
    await run('kick', { user_id: member.user_id })
    ElMessage.success('已移出')
    await loadMembers()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, '踢人失败'))
  }
}

onMounted(async () => {
  await loadBots()
  connectSocket()
})

onUnmounted(() => {
  saveCache()
  closeSocket()
})
</script>

<template>
  <div class="botops-view">
    <el-empty v-if="!bots.length" description="当前没有在线 Bot" />

    <template v-else>
      <el-card class="side-card" shadow="never">
          <template #header>
            <div class="card-header">
              <span>在线 Bot</span>
              <el-tag size="small" type="info">{{ bots.length }}</el-tag>
            </div>
          </template>

          <el-select v-model="selectedKey" class="bot-select" @change="onBotChange">
            <el-option
              v-for="bot in bots"
              :key="keyOf(bot)"
              :label="`${bot.platform} · ${bot.bot_id}`"
              :value="keyOf(bot)"
            />
          </el-select>

          <div class="caps">
            <el-tag
              v-for="entry in CAP_ENTRIES"
              :key="entry.key"
              size="small"
              effect="plain"
              :type="caps?.[entry.key] ? 'success' : 'info'"
            >
              {{ entry.label }}{{ caps?.[entry.key] ? '' : ' ×' }}
            </el-tag>
          </div>

          <el-divider />

          <el-radio-group v-model="mode" size="small" class="mode-switch" @change="onModeChange">
            <el-radio-button value="group">群聊</el-radio-button>
            <el-radio-button value="private">私聊</el-radio-button>
          </el-radio-group>

          <div class="card-header target-header">
            <span>{{ isGroup ? '群' : '私聊' }}</span>
            <el-button link type="primary" size="small" :loading="targetsLoading" @click="loadTargets">
              刷新
            </el-button>
          </div>
          <el-input
            v-model="filterText"
            size="small"
            clearable
            :placeholder="isGroup ? '搜索群号 / 群名' : '搜索用户 ID / 昵称'"
          />

          <div v-loading="targetsLoading" class="target-list">
            <button
              v-for="target in filteredTargets"
              :key="target.id"
              type="button"
              class="target-item"
              :class="{ active: target.id === selectedTargetId }"
              @click="selectTarget(target)"
            >
              <el-avatar :size="34" :src="targetAvatar(target)" class="target-avatar">
                {{ initialOf(target.name, target.id) }}
              </el-avatar>
              <span class="target-lines">
                <span class="target-name">{{ target.name || target.id }}</span>
                <span v-if="target.name" class="target-id">{{ target.id }}</span>
              </span>
              <span
                class="pin-button"
                :class="{ pinned: isPinned(target) }"
                :title="isPinned(target) ? '取消置顶' : '置顶'"
                @click.stop="togglePin(target)"
              >
                <el-icon><Top /></el-icon>
              </span>
            </button>
            <el-empty
              v-if="!filteredTargets.length"
              :description="isGroup ? '还没有记录到群' : '还没有记录到私聊'"
              :image-size="56"
            />
          </div>

          <div class="manual-target">
            <el-input
              v-model="manualTarget"
              size="small"
              :placeholder="isGroup ? '手动输入群号 / openid' : '手动输入 QQ 号 / openid'"
              @keyup.enter="selectManualTarget"
            />
            <el-button size="small" @click="selectManualTarget">打开</el-button>
          </div>
      </el-card>

      <el-card class="main-card" shadow="never">
          <template #header>
            <div class="target-bar">
              <div class="target-title-wrap">
                <el-avatar :size="42" :src="targetAvatar(selectedTarget)" class="target-avatar">
                  {{ initialOf(selectedTarget?.name || '', selectedTargetId) }}
                </el-avatar>
                <div>
                  <div class="target-title">
                    {{ selectedTarget?.name || selectedTargetId || (isGroup ? '未选择群' : '未选择私聊') }}
                  </div>
                  <div class="target-sub">
                    {{ selectedTargetId || (isGroup ? '从左侧选择或手动输入群' : '从左侧选择或手动输入用户 ID') }}
                  </div>
                </div>
              </div>
              <div class="target-actions">
                <template v-if="isGroup">
                  <el-button size="small" :icon="User" :disabled="!selectedTargetId" @click="openMembers">
                    群成员
                  </el-button>
                  <el-button
                    v-if="caps?.whole_ban"
                    size="small"
                    type="warning"
                    plain
                    :disabled="!selectedTargetId"
                    @click="toggleWholeBan"
                  >
                    全员{{ wholeBan ? '解禁' : '禁言' }}
                  </el-button>
                  <el-button
                    v-if="caps?.leave"
                    size="small"
                    type="danger"
                    plain
                    :disabled="!selectedTargetId"
                    @click="leaveGroup"
                  >
                    退群
                  </el-button>
                </template>
                <el-tag v-else size="small" type="info">私聊</el-tag>
              </div>
            </div>
          </template>

          <el-empty
            v-if="!selectedTargetId"
            :description="isGroup ? '先从左侧选择一个群' : '先从左侧选择一个私聊对象'"
          />

          <template v-else>
            <div
              ref="messageBox"
              v-loading="messagesLoading"
              class="message-list"
              @scroll.passive="updatePinned"
            >
              <div
                v-for="message in messages"
                :key="message.id"
                class="chat-row"
                :class="[
                  message.direction,
                  { recalled: message.recalled, highlight: highlightedId === message.id },
                ]"
                :data-message-id="message.id"
              >
                <el-avatar :size="38" :src="avatarFor(message)" class="chat-avatar">
                  {{ initialOf(message.user_name, message.user_id) }}
                </el-avatar>
                <div class="chat-main">
                  <div class="bubble-meta">
                    <span v-if="message.direction === 'in'" class="sender">
                      {{ message.user_name || message.user_id }}
                    </span>
                    <span class="time">{{ formatTime(message.created_at) }}</span>
                    <el-tag v-if="message.recalled" size="small" type="info">已撤回</el-tag>
                    <el-button
                      v-else-if="canRecall(message)"
                      link
                      type="primary"
                      size="small"
                      :title="currentBot?.platform === 'qq' ? 'QQ 官方只能撤回当前进程刚发送的消息' : ''"
                      @click="recall(message)"
                    >
                      撤回
                    </el-button>
                    <el-button v-if="!message.recalled" link type="primary" size="small" @click="startQuote(message)">
                      引用
                    </el-button>
                    <el-button
                      v-if="isGroup && message.direction === 'in' && !message.recalled"
                      link
                      type="primary"
                      size="small"
                      class="at-action"
                      title="直接 @ 该成员"
                      @click="mentionSender(message)"
                    >
                      @
                    </el-button>
                  </div>
                  <div v-if="message.reply" class="quote-block">
                    <div class="quote-main">
                      <span class="quote-name">{{ quotedName(message) }}</span>
                      <span class="quote-text">{{ quotedPreview(message) }}</span>
                    </div>
                    <span class="quote-jump" title="定位原消息" @click="jumpToQuote(message)">
                      <el-icon><Top /></el-icon>
                    </span>
                  </div>
                  <div
                    v-if="message.text && !isChatRecord(message) && !message.forward"
                    class="bubble"
                  >
                    <div class="bubble-text">{{ message.text }}</div>
                  </div>
                  <div
                    v-if="isChatRecord(message)"
                    class="bubble chat-record-card"
                    @click="openChatRecord(message)"
                  >
                    <div class="bubble-text chat-record-title">{{ chatRecordTitle(message) }}</div>
                    <div class="chat-record-sub">{{ chatRecordCount(message) }} 条消息 · 点击查看</div>
                  </div>
                  <div
                    v-else-if="message.forward"
                    class="bubble chat-record-card"
                    @click="openChatRecord(message)"
                  >
                    <div class="bubble-text chat-record-title">[合并转发]</div>
                    <div class="chat-record-sub">点击查看聊天记录</div>
                  </div>
                  <template v-for="(item, index) in message.media || []" :key="`${item.type}-${index}`">
                    <img
                      v-if="item.type === 'image' && item.src"
                      :src="item.thumb || item.src"
                      loading="lazy"
                      alt="图片消息"
                      title="点击查看原图"
                      class="media-image"
                      @load="scrollBottomIfPinned"
                      @error="onImageError(item)"
                      @click="openImage(item.src)"
                    />
                    <video
                      v-else-if="item.type === 'video' && item.src"
                      :src="item.src"
                      controls
                      preload="metadata"
                      class="media-video"
                      @loadedmetadata="scrollBottomIfPinned"
                    />
                    <audio
                      v-else-if="item.type === 'voice' && item.src"
                      :src="item.src"
                      controls
                      class="media-audio"
                    />
                    <div v-else class="bubble">
                      <div class="bubble-text">[{{ MEDIA_LABELS[item.type] }}]</div>
                    </div>
                  </template>
                  <div
                    v-if="!message.text && !(message.media || []).length && !message.forward"
                    class="bubble"
                  >
                    <div class="bubble-text">{{ fallbackLabel(message) }}</div>
                  </div>
                </div>
              </div>
              <el-empty
                v-if="!messages.length"
                description="还没有记录到消息；先让对方发一条消息"
                :image-size="56"
              />
            </div>

            <div class="composer">
              <div v-if="quote" class="quote-bar">
                <div class="quote-bar-main">
                  <span class="quote-bar-name">回复 {{ quote.user_name || quote.user_id }}</span>
                  <span class="quote-bar-text">{{ previewOf(quote) }}</span>
                </div>
                <el-button link @click="clearQuote">取消</el-button>
              </div>
              <div v-if="mentions.length" class="mention-chips">
                <el-tag
                  v-for="(item, index) in mentions"
                  :key="item.user_id"
                  size="small"
                  type="primary"
                  effect="light"
                  closable
                  @close="removeMention(index)"
                >
                  @{{ item.name || item.user_id }}
                </el-tag>
              </div>
              <el-input
                v-model="draft"
                type="textarea"
                :rows="3"
                resize="none"
                :placeholder="isGroup ? '输入要发送到群里的内容，Ctrl+Enter 发送' : '输入要发送的私聊内容，Ctrl+Enter 发送'"
                @keydown.ctrl.enter.prevent="send"
              />
              <div v-if="attachments.length" class="image-chips">
                <el-tag
                  v-for="(item, index) in attachments"
                  :key="`${item.kind}-${index}`"
                  size="small"
                  closable
                  @close="removeAttachment(index)"
                >
                  {{ MEDIA_LABELS[item.kind] }} · {{ item.name }}
                </el-tag>
              </div>
              <div class="composer-actions">
                <el-button
                  size="small"
                  :icon="User"
                  :disabled="!isGroup || !selectedTargetId"
                  @click="openMentions"
                >
                  提及
                </el-button>
                <el-upload :auto-upload="false" :show-file-list="false" accept="image/*" :on-change="pickImage">
                  <el-button size="small" :icon="Picture">图片</el-button>
                </el-upload>
                <el-upload :auto-upload="false" :show-file-list="false" accept="video/*" :on-change="pickVideo">
                  <el-button size="small" :icon="VideoCamera">视频</el-button>
                </el-upload>
                <el-upload
                  :auto-upload="false"
                  :show-file-list="false"
                  accept="audio/*,.mp3,.ogg,.wav,.m4a"
                  :on-change="pickVoice"
                >
                  <el-button size="small" :icon="Microphone">语音</el-button>
                </el-upload>
                <span class="composer-hint">图片 3 张 / 视频 1 个 / 语音 1 个</span>
                <div class="spacer" />
                <el-button type="primary" :loading="sending" :disabled="!canSend" @click="send">发送</el-button>
              </div>
            </div>
          </template>
      </el-card>
    </template>

    <el-drawer v-model="membersVisible" title="群成员" size="560px">
      <div class="member-toolbar">
        <span>{{ members.length }} 人</span>
        <el-button size="small" :loading="membersLoading" @click="loadMembers">刷新</el-button>
      </div>
      <el-table v-loading="membersLoading" :data="members" height="calc(100vh - 190px)">
        <el-table-column label="昵称" min-width="170">
          <template #default="{ row }">{{ row.nickname || row.card || row.user_id }}</template>
        </el-table-column>
        <el-table-column label="角色" width="90">
          <template #default="{ row }">{{ ROLE_LABELS[row.role] || row.role || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150">
          <template #default="{ row }">
            <template v-if="caps?.manage">
              <el-button link type="warning" size="small" @click="mute(row)">禁言</el-button>
              <el-button link type="danger" size="small" @click="kick(row)">踢出</el-button>
            </template>
            <span v-else class="muted">不支持</span>
          </template>
        </el-table-column>
      </el-table>
    </el-drawer>

    <el-dialog
      v-model="recordVisible"
      :title="recordTitle"
      width="560px"
      class="botops-dialog record-dialog"
    >
      <div v-loading="recordLoading" class="record-viewer">
        <div v-for="node in recordNodes" :key="node.index" class="record-node">
          <el-avatar :size="30" :src="recordAvatar(node)" class="record-avatar">
            {{ initialOf(node.sender, String(node.index)) }}
          </el-avatar>
          <div class="record-body">
            <div class="record-sender">{{ node.sender || '未知用户' }}</div>
            <div v-for="(quote, qi) in node.quotes" :key="`q-${qi}`" class="record-quote">
              <div class="record-quote-kind">{{ quote.kind || '引用消息' }}</div>
              <div class="record-quote-text">{{ quote.text || '（空）' }}</div>
            </div>
            <div v-if="node.text" class="record-text">{{ node.text }}</div>
            <div v-if="node.attachments.length" class="record-media">
              <template v-for="(att, ai) in node.attachments" :key="ai">
                <img
                  v-if="att.kind.includes('图片') || att.kind.includes('动图')"
                  :src="recordImageUrl(att.url)"
                  loading="lazy"
                  alt="图片"
                  @error="onRecordImageError"
                  @click="openRecordImage(att.url)"
                />
                <video
                  v-else-if="att.kind.includes('视频')"
                  :src="botOpsApi.proxyUrl(att.url)"
                  controls
                  preload="metadata"
                />
                <audio
                  v-else-if="att.kind.includes('语音') || att.kind.includes('音频')"
                  :src="botOpsApi.proxyUrl(att.url)"
                  controls
                />
              </template>
            </div>
          </div>
        </div>
        <el-empty
          v-if="!recordLoading && !recordNodes.length"
          description="没有可显示的聊天记录"
          :image-size="48"
        />
      </div>
    </el-dialog>

    <el-dialog v-model="mentionVisible" title="选择要 @ 的成员" width="480px" class="botops-dialog">
      <el-input v-model="mentionFilter" placeholder="搜索昵称或 QQ 号" clearable />
      <el-scrollbar height="360px" class="mention-list">
        <div
          v-for="member in filteredMembers"
          :key="member.user_id"
          class="mention-row"
          @click="addMention(member)"
        >
          <el-avatar :size="28" :src="memberAvatar(member)">
            {{ initialOf(member.nickname, member.user_id) }}
          </el-avatar>
          <div class="mention-info">
            <span class="mention-name">{{ member.card || member.nickname || member.user_id }}</span>
            <span class="mention-id">{{ member.user_id }}</span>
          </div>
          <el-tag v-if="mentionedIds.has(member.user_id)" size="small" type="success">已选</el-tag>
        </div>
        <el-empty v-if="!filteredMembers.length" description="没有匹配的成员" :image-size="48" />
      </el-scrollbar>
      <template #footer>
        <el-button type="primary" @click="mentionVisible = false">完成</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="muteVisible" width="440px" class="botops-dialog" align-center>
      <template #header>
        <div class="dialog-head">
          <el-avatar :size="46" :src="memberAvatar(muteTarget)" class="dialog-avatar">
            {{ initialOf(muteTarget?.nickname || '', muteTarget?.user_id || '') }}
          </el-avatar>
          <div class="dialog-head-text">
            <div class="dialog-title">禁言成员</div>
            <div class="dialog-sub">{{ muteTarget?.nickname || muteTarget?.user_id }}</div>
          </div>
        </div>
      </template>
      <div class="mute-options">
        <button
          v-for="option in MUTE_OPTIONS"
          :key="option.value"
          type="button"
          class="mute-option"
          :class="{ active: muteSeconds === option.value }"
          @click="muteSeconds = option.value"
        >
          {{ option.label }}
        </button>
      </div>
      <div class="dialog-tip">解除禁言请选择「解除」。</div>
      <template #footer>
        <div class="dialog-footer">
          <el-button @click="muteVisible = false">取消</el-button>
          <el-button type="primary" @click="confirmMute">确定</el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped lang="scss">
.botops-view {
  display: flex;
  gap: 16px;
  height: 100%;
  padding: 12px;
  box-sizing: border-box;
  overflow: hidden;
}

.botops-view > .el-empty {
  margin: auto;
}

.side-card,
.main-card {
  display: flex;
  flex-direction: column;
  min-height: 0;
  margin: 0;
  border-radius: 12px;
  overflow: hidden;
}

.side-card {
  flex: 0 0 280px;
}

.main-card {
  flex: 1;
  min-width: 0;
}

.side-card :deep(.el-card__body),
.main-card :deep(.el-card__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  padding: 16px;
}

.side-card :deep(.el-card__header),
.main-card :deep(.el-card__header) {
  flex: none;
}

.card-header,
.target-bar,
.composer-actions,
.member-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.card-header {
  justify-content: space-between;
}

.bot-select {
  width: 100%;
}

.caps {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}

.mode-switch {
  width: 100%;

  :deep(.el-radio-button) {
    flex: 1;
  }

  :deep(.el-radio-button__inner) {
    width: 100%;
  }
}

.target-header {
  margin: 12px 0 8px;
}

.target-list {
  flex: 1;
  min-height: 0;
  margin: 8px -6px 0;
  padding-right: 6px;
  overflow-y: auto;
}

.target-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--color-text);
  text-align: left;
  cursor: pointer;

  &:hover {
    background: var(--color-bg-secondary);
  }

  &.active {
    background: var(--color-primary-soft);
    color: var(--color-primary);
  }
}

.target-avatar {
  flex: none;
  background: var(--color-primary-soft);
  color: var(--color-primary);
  font-size: 14px;
}

.target-lines {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.pin-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  color: var(--color-text-tertiary);
  opacity: 0;
  transition:
    opacity 0.15s ease,
    color 0.15s ease,
    background 0.15s ease;

  &:hover {
    background: var(--color-bg-secondary);
    color: var(--color-primary);
  }

  &.pinned {
    background: var(--color-primary-soft);
    color: var(--color-primary);
    opacity: 1;
  }
}

.target-item:hover .pin-button {
  opacity: 1;
}

.target-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
}

.target-name {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.target-id {
  overflow: hidden;
  color: var(--color-text-tertiary);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.manual-target {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.target-bar {
  justify-content: space-between;
}

.target-title {
  font-size: 15px;
  font-weight: 700;
}

.target-sub {
  color: var(--color-text-tertiary);
  font-size: 12px;
}

.target-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.message-list {
  flex: 1;
  min-height: 0;
  padding: 6px 2px;
  overflow-y: auto;
}

.chat-row {
  display: flex;
  gap: 10px;
  padding: 8px 10px;
  align-items: flex-start;
  content-visibility: auto;
  contain-intrinsic-size: 72px;

  &.out {
    flex-direction: row-reverse;
  }

  &.recalled {
    opacity: 0.55;
  }

  &.highlight {
    border-radius: 8px;
    background: var(--color-primary-soft);
  }
}

.chat-avatar {
  flex: none;
  background: var(--color-bg-secondary);
  color: var(--color-text-secondary);
  font-size: 14px;
}

.chat-main {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  max-width: 72%;
  min-width: 0;
}

.chat-row.out .chat-main {
  align-items: flex-end;
}

.bubble-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  color: var(--color-text-tertiary);
  font-size: 11px;
}

.bubble-meta :deep(.el-button) {
  display: inline-flex;
  align-items: center;
  height: 18px;
  margin-left: 0;
  padding: 0 2px;
  line-height: 18px;
  vertical-align: middle;
}

.at-action {
  font-size: 14px;
  line-height: 1;
  transform: translateY(-1px);
}

.sender {
  color: var(--color-text-secondary);
  font-weight: 600;
}

.time {
  color: var(--color-text-tertiary);
  font-size: 11px;
}

.bubble {
  display: inline-block;
  width: fit-content;
  max-width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--color-border-light);
  border-radius: 10px;
  background: var(--color-bg-tertiary);
  color: var(--color-text);
  font-size: 13px;
  line-height: 1.6;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
  word-break: break-word;
}

.chat-row.out .bubble {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
  box-shadow: none;
}

.bubble-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.chat-record-card {
  min-width: 170px;
  text-align: left;
  cursor: pointer;
  background: var(--color-bg-secondary);
  border-color: var(--color-border-light);
}

.chat-row.out .chat-record-card {
  background: var(--color-primary);
  border-color: var(--color-primary);
}

.chat-record-title {
  font-weight: 600;
}

.chat-record-sub {
  margin-top: 2px;
  color: var(--color-text-tertiary);
  font-size: 11px;
}

.chat-row.out .chat-record-sub {
  color: rgba(255, 255, 255, 0.75);
}

.record-viewer {
  min-height: 80px;
  max-height: 62vh;
  padding-right: 4px;
  overflow-y: auto;
}

.record-node {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 2px;
  border-bottom: 1px solid var(--color-border-light);

  &:last-child {
    border-bottom: 0;
  }
}

.record-avatar {
  flex: none;
  background: var(--color-primary-soft);
  color: var(--color-primary);
  font-size: 12px;
}

.record-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.record-sender {
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.record-text {
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.record-quote {
  padding: 6px 8px;
  border-left: 3px solid var(--color-border);
  border-radius: 4px;
  background: var(--color-bg-secondary);
  color: var(--color-text-secondary);
  font-size: 12px;
}

.record-quote-kind {
  font-weight: 600;
}

.record-quote-text {
  white-space: pre-wrap;
  word-break: break-word;
}

.record-media {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;

  img {
    width: 120px;
    max-height: 160px;
    border-radius: 6px;
    object-fit: cover;
    cursor: zoom-in;
  }

  video {
    max-width: 220px;
    max-height: 220px;
    border-radius: 6px;
  }

  audio {
    width: 220px;
    max-width: 100%;
  }
}

.quote-block {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  margin-bottom: 4px;
  padding: 5px 10px;
  border-left: 3px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-bg-secondary);
  color: var(--color-text-secondary);
  font-size: 12px;
}

.quote-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.quote-jump {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  color: var(--color-text-tertiary);
  cursor: pointer;

  &:hover {
    background: var(--color-primary-soft);
    color: var(--color-primary);
  }
}

.quote-name {
  font-weight: 600;
}

.quote-text {
  overflow: hidden;
  color: var(--color-text-tertiary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.quote-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  padding: 6px 10px;
  border-left: 3px solid var(--color-primary);
  border-radius: 6px;
  background: var(--color-bg-secondary);
}

.quote-bar-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.quote-bar-name {
  color: var(--color-text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.quote-bar-text {
  overflow: hidden;
  color: var(--color-text-tertiary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mention-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.mention-list {
  margin-top: 10px;
}

.mention-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 6px;
  border-radius: 6px;
  cursor: pointer;

  &:hover {
    background: var(--color-bg-secondary);
  }
}

.mention-info {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.mention-name {
  font-size: 13px;
}

.mention-id {
  color: var(--color-text-tertiary);
  font-size: 11px;
}

.media-image {
  display: block;
  width: auto;
  height: auto;
  max-width: 320px;
  max-height: 600px;
  margin-top: 6px;
  border-radius: 8px;
  object-fit: contain;
  cursor: zoom-in;
}

.media-video {
  display: block;
  max-width: 280px;
  max-height: 280px;
  margin-top: 6px;
  border-radius: 8px;
  background: #000;
}

.media-audio {
  display: block;
  width: 240px;
  max-width: 100%;
  margin-top: 6px;
}

.composer {
  flex: none;
  padding-top: 12px;
  border-top: 1px solid var(--color-border-light);
}

@media (max-width: 900px) {
  .botops-view {
    flex-direction: column;
    height: auto;
    overflow-y: auto;
  }

  .side-card {
    flex: none;
    width: 100%;
    max-height: 60vh;
  }

  .main-card {
    height: 70vh;
  }
}

.image-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.composer-actions {
  margin-top: 10px;
}

.composer-hint,
.muted {
  color: var(--color-text-tertiary);
  font-size: 12px;
}

.spacer {
  flex: 1;
}

.member-toolbar {
  justify-content: space-between;
  margin-bottom: 10px;
}

.dialog-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.dialog-avatar {
  flex: none;
  background: var(--color-primary-soft);
  color: var(--color-primary);
}

.dialog-title {
  font-size: 16px;
  font-weight: 700;
}

.dialog-sub {
  margin-top: 2px;
  color: var(--color-text-tertiary);
  font-size: 12px;
}

.mute-options {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}

.mute-option {
  padding: 10px 0;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-bg);
  color: var(--color-text-secondary);
  font-size: 13px;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    color 0.15s ease,
    background 0.15s ease;

  &:hover {
    border-color: var(--color-primary);
    color: var(--color-primary);
  }

  &.active {
    border-color: var(--color-primary);
    background: var(--color-primary-soft);
    color: var(--color-primary);
    font-weight: 600;
  }
}

.dialog-tip {
  margin-top: 12px;
  color: var(--color-text-tertiary);
  font-size: 12px;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

:global(.botops-dialog) {
  border-radius: 16px;
  overflow: hidden;
}

:global(.botops-dialog .el-dialog__header) {
  margin-right: 0;
  padding-bottom: 4px;
}

:global(.botops-dialog .el-dialog__body) {
  padding-top: 12px;
}

:global(.botops-dialog .el-dialog__footer) {
  padding-top: 4px;
}

:global(.botops-confirm) {
  width: 380px;
  padding: 22px 24px 18px;
  border-radius: 16px;
}

:global(.botops-confirm .el-message-box__title) {
  font-size: 16px;
  font-weight: 700;
}

:global(.botops-confirm .el-message-box__message) {
  color: var(--color-text-secondary);
  line-height: 1.7;
}

:global(.botops-confirm .el-message-box__btns) {
  padding-top: 18px;
}

:global(.botops-confirm .el-button) {
  border-radius: 8px;
}

:global(.botops-confirm .el-message-box__status) {
  font-size: 22px;
}
</style>
