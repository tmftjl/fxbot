import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import {
  ArrowDown,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
  Square,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import {
  localChatApi,
  type LocalChatMessage,
} from '@/lib/api/account'
import { cn } from '@/lib/utils'

interface Conversation {
  id: string
  title: string
}

const LIST_KEY = 'fxbot-console-local-conversations'
const ACTIVE_KEY = 'fxbot-console-local-active'
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const DEFAULT_OPTION = '__default__'

function makeUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 0x0f) | 0x40
  bytes[8] = (bytes[8]! & 0x3f) | 0x80
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

function readConversations(): Conversation[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(LIST_KEY) || '[]')
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter(
        (row): row is Conversation =>
          Boolean(row) &&
          typeof row === 'object' &&
          typeof (row as Conversation).id === 'string' &&
          UUID_PATTERN.test((row as Conversation).id) &&
          typeof (row as Conversation).title === 'string',
      )
      .slice(0, 20)
  } catch {
    return []
  }
}

function readActive(): string {
  try {
    const value = window.localStorage.getItem(ACTIVE_KEY) || ''
    return UUID_PATTERN.test(value) ? value : ''
  } catch {
    return ''
  }
}

export default function LocalChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>(() => readConversations())
  const [activeId, setActiveId] = useState<string>(() => readActive())
  const [messages, setMessages] = useState<LocalChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [nickname, setNickname] = useState('控制台用户')
  const [persona, setPersona] = useState('')
  const [provider, setProvider] = useState('')
  const [personas, setPersonas] = useState<string[]>([])
  const [providers, setProviders] = useState<string[]>([])
  const [effectivePersona, setEffectivePersona] = useState('FxBot')
  const [canChat, setCanChat] = useState(true)

  const [optionsLoading, setOptionsLoading] = useState(true)
  const [optionsError, setOptionsError] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [sendError, setSendError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [status, setStatus] = useState('')
  const [confirmClear, setConfirmClear] = useState(false)
  const [showJump, setShowJump] = useState(false)

  const activeIdRef = useRef(activeId)
  const disposedRef = useRef(false)
  const sequenceRef = useRef(0)
  const pollingRef = useRef<number | null>(null)
  const controllerRef = useRef<AbortController | null>(null)
  const streamingRef = useRef(false)
  const retryIdRef = useRef<string | null>(null)
  const retryPayloadRef = useRef('')
  const turnMessageIdRef = useRef<string | null>(null)
  const historyRef = useRef<HTMLDivElement | null>(null)
  const followRef = useRef(true)

  const applyActive = (id: string) => {
    activeIdRef.current = id
    setActiveId(id)
  }

  const clearPolling = () => {
    if (pollingRef.current !== null) {
      window.clearTimeout(pollingRef.current)
      pollingRef.current = null
    }
  }

  const scrollToBottom = (behavior: ScrollBehavior = 'auto') => {
    const element = historyRef.current
    if (!element) return
    element.scrollTo({ top: element.scrollHeight, behavior })
    followRef.current = true
    setShowJump(false)
  }

  async function refreshHistory(id: string, keepLive = false, forceBinding = false) {
    clearPolling()
    const seq = sequenceRef.current
    setLoading(true)
    try {
      const state = await localChatApi.history(id)
      if (disposedRef.current || id !== activeIdRef.current || seq !== sequenceRef.current) return
      if (!streamingRef.current && (!keepLive || state.items.length > 0)) {
        setMessages(state.items)
      }
      if (forceBinding || state.persona || state.items.length > 0) {
        setPersona(state.persona || '')
      }
      if (forceBinding || state.provider || state.items.length > 0) {
        setProvider(state.provider || '')
      }
      setEffectivePersona(state.effective_persona || 'FxBot')
      setCanChat(state.can_chat)
      turnMessageIdRef.current = state.message_id || null
      setHistoryError(null)
      if (!streamingRef.current) {
        setBusy(state.running)
        if (state.running) {
          setStatus('会话仍在处理中，可停止或稍后刷新')
          schedulePoll(id)
        } else {
          clearPolling()
          setStatus((previous) =>
            previous.startsWith('会话仍在处理中') ? '' : previous,
          )
        }
      }
    } catch (loadError) {
      if (disposedRef.current || id !== activeIdRef.current || seq !== sequenceRef.current) return
      setHistoryError(getApiErrorMessage(loadError, '加载对话失败，请重试'))
    } finally {
      if (!disposedRef.current && id === activeIdRef.current && seq === sequenceRef.current) {
        setLoading(false)
      }
    }
  }

  function schedulePoll(id: string) {
    clearPolling()
    if (disposedRef.current || streamingRef.current) return
    pollingRef.current = window.setTimeout(() => {
      void refreshHistory(id)
    }, 2000)
  }

  async function loadOptions() {
    setOptionsLoading(true)
    try {
      const options = await localChatApi.options()
      if (disposedRef.current) return
      setPersonas(options.personas)
      setProviders(options.providers)
      setOptionsError(null)
    } catch (loadError) {
      if (!disposedRef.current) {
        setOptionsError(getApiErrorMessage(loadError, '加载人格和模型选项失败，请刷新重试'))
      }
    } finally {
      if (!disposedRef.current) setOptionsLoading(false)
    }
  }

  useEffect(() => {
    disposedRef.current = false
    let cancelled = false

    void (async () => {
      setOptionsLoading(true)
      try {
        const options = await localChatApi.options()
        if (cancelled) return
        setPersonas(options.personas)
        setProviders(options.providers)
        setOptionsError(null)
      } catch (loadError) {
        if (!cancelled) {
          setOptionsError(
            getApiErrorMessage(loadError, '加载人格和模型选项失败，请刷新重试'),
          )
        }
      } finally {
        if (!cancelled) setOptionsLoading(false)
      }
      if (cancelled) return

      const stored = readConversations()
      let id = readActive()
      if (!stored.some((item) => item.id === id)) id = stored[0]?.id ?? ''
      if (!id) {
        id = makeUuid()
        setConversations([{ id, title: '新对话' }])
      } else {
        setConversations(stored)
      }
      applyActive(id)
      await refreshHistory(id, false, true)
    })()

    return () => {
      cancelled = true
      disposedRef.current = true
      sequenceRef.current += 1
      clearPolling()
      controllerRef.current?.abort()
      controllerRef.current = null
      streamingRef.current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem(LIST_KEY, JSON.stringify(conversations.slice(0, 20)))
      if (activeId) window.localStorage.setItem(ACTIVE_KEY, activeId)
    } catch {
      // 本地列表不可用时不影响服务端历史。
    }
  }, [conversations, activeId])

  useEffect(() => {
    if (followRef.current) {
      const element = historyRef.current
      if (element) element.scrollTop = element.scrollHeight
    }
  }, [messages, status])

  const retitleConversation = (id: string, text: string) => {
    setConversations((previous) =>
      previous.map((item) =>
        item.id === id && item.title === '新对话'
          ? { ...item, title: text.slice(0, 20) }
          : item,
      ),
    )
  }

  const selectConversation = (id: string) => {
    if (busy || clearing || id === activeIdRef.current) return
    sequenceRef.current += 1
    clearPolling()
    controllerRef.current?.abort()
    controllerRef.current = null
    streamingRef.current = false
    retryIdRef.current = null
    turnMessageIdRef.current = null
    applyActive(id)
    setMessages([])
    setStatus('')
    setSendError(null)
    setHistoryError(null)
    setBusy(false)
    setCanChat(true)
    followRef.current = true
    setShowJump(false)
    void refreshHistory(id, false, true)
  }

  const newConversation = () => {
    if (busy || clearing) return
    const id = makeUuid()
    setConversations((previous) => [{ id, title: '新对话' }, ...previous].slice(0, 20))
    selectConversation(id)
  }

  const send = async () => {
    const id = activeIdRef.current
    const text = draft.trim()
    if (!id || !text || busy || loading || clearing || !canChat || streamingRef.current) return

    const payloadKey = JSON.stringify({ text, nickname: nickname.trim() || '控制台用户', persona, provider })
    const messageId = retryIdRef.current && retryPayloadRef.current === payloadKey ? retryIdRef.current : makeUuid()
    retryIdRef.current = messageId
    retryPayloadRef.current = payloadKey
    turnMessageIdRef.current = messageId
    const seq = ++sequenceRef.current
    const controller = new AbortController()
    controllerRef.current = controller
    streamingRef.current = true
    let accepted = false
    const localUserId = `local-user-${messageId}`

    clearPolling()
    setBusy(true)
    setSendError(null)
    setHistoryError(null)
    setStatus('正在接收消息')
    setDraft('')
    followRef.current = true
    setMessages((previous) => [...previous, { id: localUserId, role: 'user', content: text }])
    retitleConversation(id, text)

    try {
      await localChatApi.send(
        id,
        {
          text,
          message_id: messageId,
          nickname: nickname.trim() || '控制台用户',
          persona,
          provider,
        },
        (event) => {
          if (
            disposedRef.current ||
            seq !== sequenceRef.current ||
            id !== activeIdRef.current
          ) {
            return
          }
          switch (event.type) {
            case 'accepted':
              accepted = true
              retryIdRef.current = null
              setStatus('正在思考…')
              if (event.content) {
                setMessages((previous) =>
                  previous.map((item) =>
                    item.id === localUserId ? { ...item, content: event.content! } : item,
                  ),
                )
              }
              break
            case 'message':
              setMessages((previous) => [
                ...previous,
                {
                  id: event.id || makeUuid(),
                  role: 'assistant',
                  content: event.content || '',
                },
              ])
              break
            case 'status':
              setStatus(event.content || '正在思考…')
              break
            case 'error':
              setSendError(event.content || '本轮对话未能完成，请稍后重试')
              setStatus('')
              break
            case 'done':
              setStatus('')
              break
            default:
              break
          }
        },
        controller.signal,
      )

      if (
        disposedRef.current ||
        seq !== sequenceRef.current ||
        id !== activeIdRef.current
      ) {
        return
      }
      // 流正常结束代表服务端已接收入口消息，后续重发不应复用本次 ID。
      retryIdRef.current = null
      streamingRef.current = false
      setBusy(false)
      setStatus('')
      await refreshHistory(id, true)
    } catch (sendFailure) {
      if (
        disposedRef.current ||
        seq !== sequenceRef.current ||
        id !== activeIdRef.current
      ) {
        return
      }
      streamingRef.current = false
      if (controller.signal.aborted) {
        setStatus('已停止')
        setBusy(false)
        await refreshHistory(id, true)
      } else {
        const message = getApiErrorMessage(
          sendFailure,
          '发送失败，请检查 AI 开关、人格和模型配置后重试',
        )
        const duplicate =
          sendFailure instanceof ApiError &&
          sendFailure.status === 409 &&
          /已经接收|duplicate/i.test(message)
        setSendError(message)
        setStatus('')
        if (duplicate) {
          // 服务端已接收同一 message_id，重发只会继续被去重；刷新后展示真实历史。
          retryIdRef.current = null
          toast.info('这条消息已经接收，正在刷新历史')
        } else if (!accepted) {
          setMessages((previous) => previous.filter((item) => item.id !== localUserId))
          setDraft((current) => current || text)
          toast.error('发送失败，已保留草稿；再次发送会复用本次请求 ID')
        } else {
          retryIdRef.current = null
        }
        setBusy(false)
        await refreshHistory(id, true)
      }
    } finally {
      if (
        !disposedRef.current &&
        seq === sequenceRef.current &&
        id === activeIdRef.current
      ) {
        streamingRef.current = false
        if (controllerRef.current === controller) controllerRef.current = null
      }
    }
  }

  const stop = async () => {
    const id = activeIdRef.current
    const target = turnMessageIdRef.current || retryIdRef.current
    if (!id) return
    clearPolling()
    setStatus('正在停止…')
    if (!target) {
      controllerRef.current?.abort()
      controllerRef.current = null
      streamingRef.current = false
      setBusy(false)
      setSendError('没有找到正在处理的轮次，已停止浏览器读取；请刷新会话状态')
      return
    }
    try {
      const result = await localChatApi.stop(id, target)
      if (result.stopped) toast.success('已停止本轮回复')
      else toast.info('该轮次已结束，正在刷新历史')
    } catch (stopError) {
      toast.error(getApiErrorMessage(stopError, '停止失败，请重试'))
    } finally {
      controllerRef.current?.abort()
      controllerRef.current = null
      streamingRef.current = false
      retryIdRef.current = null
      if (id === activeIdRef.current) {
        await refreshHistory(id, true)
      }
    }
  }

  const clearConversation = async () => {
    const id = activeIdRef.current
    if (!id || clearing) return
    setClearing(true)
    sequenceRef.current += 1
    clearPolling()
    controllerRef.current?.abort()
    controllerRef.current = null
    streamingRef.current = false
    setBusy(false)
    try {
      const result = await localChatApi.clear(id)
      if (id !== activeIdRef.current) return
      setMessages([])
      setStatus('')
      setSendError(null)
      setHistoryError(null)
      retryIdRef.current = null
      turnMessageIdRef.current = null
      setDraft('')
      if (result.history_cleared) {
        toast.success('对话已清空')
      } else {
        toast.warning('内存历史已清空，但持久化清理未确认成功')
      }
      await refreshHistory(id, false, true)
    } catch (clearError) {
      if (id === activeIdRef.current) {
        toast.error(getApiErrorMessage(clearError, '清空对话失败，请重试'))
      }
    } finally {
      if (!disposedRef.current && id === activeIdRef.current) {
        setClearing(false)
        setConfirmClear(false)
      }
    }
  }

  const onHistoryScroll = () => {
    const element = historyRef.current
    if (!element) return
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight
    followRef.current = distance < 80
    setShowJump(distance > 160)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault()
      void send()
    }
  }

  const canSend =
    Boolean(activeId) &&
    draft.trim().length > 0 &&
    !busy &&
    !loading &&
    !clearing &&
    canChat

  const header = (
    <AiPageHeader
      title="直接对话"
      subtitle="独立 WebUI 会话 · 复用规划、人格与记忆 · 无需真实 Bot 在线"
      actions={
        <>
          <Button variant="outline" onClick={newConversation} disabled={busy || clearing}>
            <Plus className="h-4 w-4" />
            新对话
          </Button>
          <Button
            variant="outline"
            onClick={() => setConfirmClear(true)}
            disabled={!activeId || clearing}
          >
            <Trash2 className="h-4 w-4" />
            清空
          </Button>
          <Button
            variant="ghost"
            size="icon"
            title="刷新会话历史"
            disabled={!activeId || loading || busy || clearing}
            onClick={() => void refreshHistory(activeIdRef.current, false, true)}
          >
            <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          </Button>
        </>
      }
    />
  )

  return (
    <div className="page-fill flex min-h-0 flex-col gap-3">
      {header}

      {optionsError && (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-2">
            <span>{optionsError}</span>
            <Button variant="outline" size="sm" onClick={() => void loadOptions()}>
              重新加载选项
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {historyError && (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-2">
            <span>{historyError}</span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void refreshHistory(activeIdRef.current, false, true)}
            >
              重试
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex min-h-0 flex-1 flex-col gap-3 md:flex-row">
        <Card className="flex shrink-0 flex-col p-2 md:w-[210px]">
          <div className="mb-2 hidden px-2 pt-1 text-xs font-medium text-muted-foreground md:block">
            本机对话
          </div>
          <div className="flex gap-1 overflow-x-auto pb-1 md:flex-col md:overflow-visible md:pb-0">
            {conversations.map((conversation) => (
              <button
                key={conversation.id}
                type="button"
                disabled={busy || clearing}
                onClick={() => selectConversation(conversation.id)}
                className={cn(
                  'flex max-w-[170px] shrink-0 items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm transition-colors md:max-w-none',
                  conversation.id === activeId
                    ? 'bg-primary/10 font-medium text-primary'
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                  (busy || clearing) && 'cursor-not-allowed opacity-60',
                )}
              >
                <MessageSquare className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{conversation.title}</span>
              </button>
            ))}
            {conversations.length === 0 && (
              <p className="px-2 py-1 text-xs text-muted-foreground">还没有本机对话</p>
            )}
          </div>
          <p className="mt-3 hidden px-2 text-xs leading-relaxed text-muted-foreground md:block">
            会话入口保存在此浏览器；历史沿用系统短期上下文配置。
          </p>
        </Card>

        <Card className="flex min-h-[520px] min-w-0 flex-1 flex-col overflow-hidden md:min-h-0">
          <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
            <Select
              value={persona || DEFAULT_OPTION}
              onValueChange={(value) => setPersona(value === DEFAULT_OPTION ? '' : value)}
              disabled={optionsLoading || busy || loading || clearing || messages.length > 0}
            >
              <SelectTrigger className="h-9 w-40" aria-label="人格">
                <SelectValue placeholder={optionsLoading ? '加载人格…' : '全局人格'} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={DEFAULT_OPTION}>全局人格</SelectItem>
                {personas.map((name) => (
                  <SelectItem key={name} value={name}>
                    {name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select
              value={provider || DEFAULT_OPTION}
              onValueChange={(value) => setProvider(value === DEFAULT_OPTION ? '' : value)}
              disabled={optionsLoading || busy || loading || clearing}
            >
              <SelectTrigger className="h-9 w-40" aria-label="回复模型">
                <SelectValue placeholder={optionsLoading ? '加载模型…' : '全局模型'} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={DEFAULT_OPTION}>全局模型</SelectItem>
                {providers.map((name) => (
                  <SelectItem key={name} value={name}>
                    {name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input
              value={nickname}
              maxLength={32}
              aria-label="你的昵称"
              placeholder="你的昵称"
              className="h-9 w-36"
              disabled={busy}
              onChange={(event) => setNickname(event.target.value)}
            />
            {messages.length > 0 && (
              <span className="text-xs text-muted-foreground">
                人格已锁定，清空会话后可切换
              </span>
            )}
          </div>

          {!canChat && (
            <Alert variant="warning" className="m-3 mb-0">
              <AlertDescription>
                AI 已关闭，或当前不在允许回复的时间内。可在对话设置中检查。
              </AlertDescription>
            </Alert>
          )}

          <div className="relative flex min-h-0 flex-1 flex-col">
            <div
              ref={historyRef}
              onScroll={onHistoryScroll}
              role="log"
              aria-live="polite"
              aria-busy={busy}
              className="min-h-0 flex-1 overflow-y-auto px-4 py-4"
            >
              {messages.length === 0 && !loading && (
                <div className="mx-auto mt-16 max-w-md text-center text-muted-foreground">
                  <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                    <MessageSquare className="h-7 w-7" />
                  </div>
                  <h2 className="text-base font-semibold text-foreground">
                    和 {effectivePersona} 聊一会儿
                  </h2>
                  <p className="mt-2 text-sm leading-relaxed">
                    从一句问候开始。这里的消息不会发到 QQ 或其他真实平台。
                  </p>
                </div>
              )}

              {loading && messages.length === 0 && (
                <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  正在加载历史…
                </div>
              )}

              <div className="space-y-5">
                {messages.map((message) => (
                  <div
                    key={message.id}
                    className={cn(
                      'flex flex-col gap-1',
                      message.role === 'user' ? 'items-end' : 'items-start',
                    )}
                  >
                    <span className="text-xs text-muted-foreground">
                      {message.role === 'user'
                        ? nickname.trim() || '我'
                        : effectivePersona}
                    </span>
                    <div
                      className={cn(
                        'max-w-[min(86%,780px)] whitespace-pre-wrap break-words rounded-xl px-4 py-3 text-sm leading-relaxed',
                        message.role === 'user'
                          ? 'bg-primary text-primary-foreground'
                          : 'bg-muted text-foreground',
                      )}
                    >
                      {message.content}
                    </div>
                  </div>
                ))}
              </div>

              {(busy || status) && (
                <div className="mt-4 flex items-center gap-2 text-xs text-muted-foreground">
                  {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  <span>{status || (busy ? '正在思考…' : '')}</span>
                </div>
              )}
            </div>

            {showJump && (
              <Button
                variant="outline"
                size="sm"
                className="absolute bottom-3 right-3 shadow"
                onClick={() => scrollToBottom('smooth')}
              >
                <ArrowDown className="h-3.5 w-3.5" />
                回到最新
              </Button>
            )}
          </div>

          {sendError && (
            <Alert variant="destructive" className="mx-3 mt-3">
              <AlertDescription className="space-y-2">
                <p>{sendError}</p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void refreshHistory(activeIdRef.current, true, true)}
                  >
                    刷新状态
                  </Button>
                  {draft.trim() && !busy && !clearing && canChat && (
                    <Button size="sm" onClick={() => void send()}>
                      重试发送
                    </Button>
                  )}
                </div>
              </AlertDescription>
            </Alert>
          )}

          <div className="border-t p-3">
            <div className="rounded-lg border bg-background/60">
              <Textarea
                value={draft}
                maxLength={8000}
                rows={3}
                placeholder="输入消息，Enter 发送，Shift + Enter 换行"
                aria-label="消息内容"
                disabled={clearing}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={onKeyDown}
                className="min-h-[64px] resize-none border-0 bg-transparent focus-visible:ring-0"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 px-2 pb-2">
                <span className="text-xs text-muted-foreground">
                  {clearing
                    ? '正在清空会话…'
                    : `仅文字收发 · 不赋予真实平台操作权限 · ${draft.length}/8000`}
                </span>
                {busy ? (
                  <Button variant="outline" onClick={() => void stop()} disabled={clearing}>
                    <Square className="h-4 w-4" />
                    停止
                  </Button>
                ) : (
                  <Button onClick={() => void send()} disabled={!canSend}>
                    <Send className="h-4 w-4" />
                    发送
                  </Button>
                )}
              </div>
            </div>
          </div>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmClear}
        onOpenChange={(open) => {
          if (!clearing) setConfirmClear(open)
        }}
        title="清空当前对话"
        description="清空本会话的短期历史，并停止正在进行的回复；不会删除其他会话或长期记忆。"
        confirmLabel="清空对话"
        destructive
        loading={clearing}
        onConfirm={() => void clearConversation()}
      />
    </div>
  )
}
