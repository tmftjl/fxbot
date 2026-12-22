// Layout and interaction adapted from gsuid_hub session-chat/Composer (GPL-3.0).
import {
  forwardRef,
  useCallback,
  useImperativeHandle,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
} from 'react'
import {
  AlertTriangle,
  AtSign,
  FileUp,
  ImagePlus,
  Loader2,
  Quote,
  Send,
  X,
} from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { getApiErrorMessage } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import type {
  BotOpsBot,
  BotOpsMember,
  BotOpsMessage,
  SendPayload,
  SendTarget,
  UploadedFile,
} from '@/lib/api/botops'

type AttachmentKind = 'image' | 'video' | 'voice' | 'file'
type Mode = 'plain' | 'markdown' | 'card' | 'rich'
const MODES = [{ value: 'plain', label: '普通' }, { value: 'markdown', label: 'MD消息' },
  { value: 'card', label: 'Card' }, { value: 'rich', label: '富媒体' }]
const TIPS: Record<Mode, string> = {
  plain: 'Enter 发送，Shift+Enter 换行；可粘贴或选择图片',
  markdown: 'Markdown 正文，平台不支持时适配器会自己降级',
  card: '图文卡片：能不能发出去取决于协议端',
  rich: '富媒体：直接把文件交给适配器上传，走富媒体通道',
}
const CARD_FIELDS = [{ key: 'title', placeholder: '标题' }, { key: 'description', placeholder: '描述文本' },
  { key: 'pic_url', placeholder: 'https://图片链接' }, { key: 'url', placeholder: 'https://跳转链接' }] as const

function classifyFile(file: File): AttachmentKind {
  const extension = file.name.split('.').pop()?.toLowerCase() || ''
  if (file.type.startsWith('image/') || ['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp'].includes(extension)) return 'image'
  if (file.type.startsWith('video/') || ['mp4', 'mov', 'mkv', 'avi', 'webm'].includes(extension)) return 'video'
  if (file.type.startsWith('audio/') || ['mp3', 'wav', 'flac', 'aac', 'ogg', 'm4a', 'silk', 'amr'].includes(extension)) return 'voice'
  return 'file'
}

export interface ComposerAttachment {
  id: string
  kind: AttachmentKind
  file: File
  name: string
}

export interface ComposerHandle {
  setQuote: (message: BotOpsMessage | null) => void
  addMention: (member: BotOpsMember) => void
  focus: () => void
}

interface ComposerProps {
  bot: BotOpsBot | null
  isGroup: boolean
  target: SendTarget | null
  sendError: string
  sendUnknown: boolean
  onSend: (payload: SendPayload) => Promise<boolean>
  loadMembers: () => Promise<BotOpsMember[]>
}

const ATTACHMENT_LABEL: Record<AttachmentKind, string> = {
  image: '图片',
  video: '视频',
  voice: '语音',
  file: '文件',
}

const LIMITS: Record<AttachmentKind, { count: number; mb: number }> = {
  image: { count: 9, mb: 32 },
  video: { count: 1, mb: 30 },
  voice: { count: 1, mb: 10 },
  file: { count: 1, mb: 30 },
}

function sizeText(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function readDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(reader.error || new Error('读取文件失败'))
    reader.readAsDataURL(file)
  })
}

function quotePreview(message: BotOpsMessage): string {
  const text = (message.text || '').replace(/\s+/g, ' ').trim()
  if (text) return text.length > 60 ? `${text.slice(0, 60)}…` : text
  const segments = Array.isArray(message.segments) ? message.segments : []
  const first = segments.find((seg) => seg.type !== 'reply')
  if (!first) return '引用了一条消息'
  switch (first.type) {
    case 'text':
      return first.text.slice(0, 60)
    case 'markdown':
      return first.content.slice(0, 60)
    case 'card':
      return first.content.title || first.content.description || '[图文卡片]'
    case 'image':
      return '[图片]'
    case 'video':
      return '[视频]'
    case 'voice':
      return '[语音]'
    case 'file':
      return `[文件] ${first.name || ''}`.trim()
    case 'forward':
      return '[合并转发]'
    case 'face':
      return first.text || '[表情]'
    default:
      return '引用了一条消息'
  }
}

function quoteSender(message: BotOpsMessage): string {
  return message.sender?.name || message.user_name || message.sender?.id || message.user_id || '原消息'
}

export const Composer = forwardRef<ComposerHandle, ComposerProps>(function Composer(
  { bot, isGroup, target, sendError, sendUnknown, onSend, loadMembers },
  ref,
) {
  const [text, setText] = useState('')
  const [mode, setMode] = useState<Mode>('plain')
  const [markdown, setMarkdown] = useState('')
  const [cardValues, setCardValues] = useState<Record<string, string>>({})
  const [attachments, setAttachments] = useState<ComposerAttachment[]>([])
  const [mentions, setMentions] = useState<Array<{ user_id: string; name: string }>>([])
  const [quote, setQuoteState] = useState<BotOpsMessage | null>(null)
  const [sending, setSending] = useState(false)
  const [localError, setLocalError] = useState('')

  const [mentionOpen, setMentionOpen] = useState(false)
  const [memberList, setMemberList] = useState<BotOpsMember[]>([])
  const [memberLoading, setMemberLoading] = useState(false)
  const [memberError, setMemberError] = useState('')
  const [memberFilter, setMemberFilter] = useState('')

  const sendingRef = useRef(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const imageInput = useRef<HTMLInputElement>(null)
  const mediaInput = useRef<HTMLInputElement>(null)

  const hasFile = attachments.some((item) => item.kind === 'file')
  const fileCapable = !!bot?.capabilities.file
  const sendCapable = !!bot?.capabilities.send
  const body = mode === 'markdown' ? markdown : text
  const hasContent = mode === 'card' ? Object.values(cardValues).some((value) => value.trim())
    : mode === 'rich' ? attachments.length > 0 : !!body.trim() || attachments.length > 0 || mentions.length > 0

  useImperativeHandle(
    ref,
    () => ({
      setQuote(message) {
        setQuoteState(message)
        textareaRef.current?.focus()
      },
      addMention(member) {
        if (!isGroup) return
        setMentions((current) => {
          if (current.some((item) => item.user_id === member.user_id)) {
            toast.info('已经 @ 过这个成员了')
            return current
          }
          if (current.length >= 10) {
            toast.warning('一次最多 @ 10 人')
            return current
          }
          return [
            ...current,
            {
              user_id: member.user_id,
              name: member.card || member.nickname || member.user_id,
            },
          ]
        })
      },
      focus() {
        textareaRef.current?.focus()
      },
    }),
    [isGroup],
  )

  const addFiles = useCallback(
    (kind: AttachmentKind, picked: File[]) => {
      if (picked.length === 0) return
      const limit = LIMITS[kind]
      setLocalError('')

      if (kind === 'file') {
        if (!fileCapable) {
          toast.error('当前 Bot 不支持发送普通文件')
          return
        }
        if (body.trim() || mentions.length > 0 || quote || attachments.length > 0) {
          toast.error('普通文件需要单独发送，请先清空文字、引用和附件')
          return
        }
        const file = picked[0]
        if (!file) return
        if (file.size > limit.mb * 1024 * 1024) {
          toast.error(`单个文件不能超过 ${limit.mb}MB`)
          return
        }
        setAttachments([
          { id: `${Date.now()}-${Math.random()}`, kind, file, name: file.name || 'file' },
        ])
        return
      }

      if (hasFile) {
        toast.error('已选择普通文件，普通文件不能与图片、视频、语音混发')
        return
      }
      const existing = attachments.filter((item) => item.kind === kind)
      let room = Math.max(0, limit.count - existing.length)
      if (room === 0) {
        toast.warning(`最多发送 ${limit.count} 个${ATTACHMENT_LABEL[kind]}`)
        return
      }
      const added: ComposerAttachment[] = []
      for (const file of picked) {
        if (room <= 0) {
          toast.warning(`最多发送 ${limit.count} 个${ATTACHMENT_LABEL[kind]}`)
          break
        }
        if (file.size > limit.mb * 1024 * 1024) {
          toast.warning(`单个${ATTACHMENT_LABEL[kind]}不能超过 ${limit.mb}MB`)
          continue
        }
        added.push({
          id: `${Date.now()}-${Math.random()}-${added.length}`,
          kind,
          file,
          name: file.name || `${kind}-${Date.now()}`,
        })
        room -= 1
      }
      if (added.length) setAttachments((current) => [...current, ...added])
    },
    [attachments, fileCapable, hasFile, mentions.length, quote, body],
  )

  const onPick = (kind: AttachmentKind) => (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || [])
    addFiles(kind, files)
    event.target.value = ''
  }

  const removeAttachment = (id: string) => {
    setAttachments((current) => current.filter((item) => item.id !== id))
  }

  const reset = () => {
    setText('')
    setMarkdown('')
    setCardValues({})
    setAttachments([])
    setMentions([])
    setQuoteState(null)
    setLocalError('')
  }

  const openMentions = async () => {
    if (!isGroup) return
    setMentionOpen(true)
    setMemberFilter('')
    if (memberList.length > 0) return
    setMemberLoading(true)
    setMemberError('')
    try {
      const list = await loadMembers()
      setMemberList(list)
    } catch (error) {
      setMemberError(getApiErrorMessage(error, '加载群成员失败'))
    } finally {
      setMemberLoading(false)
    }
  }

  const addMention = (member: BotOpsMember) => {
    setMentions((current) => {
      if (current.some((item) => item.user_id === member.user_id)) return current
      if (current.length >= 10) {
        toast.warning('一次最多 @ 10 人')
        return current
      }
      return [
        ...current,
        {
          user_id: member.user_id,
          name: member.card || member.nickname || member.user_id,
        },
      ]
    })
  }

  const canSend =
    !!target &&
    !!bot &&
    sendCapable &&
    !sending &&
    hasContent &&
    (mode === 'card' || !hasFile || (!body.trim() && mentions.length === 0 && !quote))

  const submit = async () => {
    if (sendingRef.current) return
    if (!target || !bot) return
    if (!sendCapable) {
      toast.error('当前 Bot 不支持发送消息')
      return
    }
    if (!hasContent) return
    if (mode !== 'card' && hasFile && (body.trim() || mentions.length > 0 || quote)) {
      toast.error('普通文件需要单独发送')
      return
    }
    sendingRef.current = true
    setSending(true)
    setLocalError('')
    try {
      const encoded = await Promise.all(
        (mode === 'card' ? [] : attachments).map(async (item) => ({ ...item, data: await readDataUrl(item.file) })),
      )
      const pick = (kind: AttachmentKind): UploadedFile[] =>
        encoded
          .filter((item) => item.kind === kind)
          .map((item) => ({ data: item.data, name: item.name }))

      const payload: SendPayload = {
        mode,
        platform: target.platform,
        bot_id: target.bot_id,
        target_type: target.target_type,
        target_id: target.target_id,
      }
      if (mode === 'card') {
        payload.card = { type: 'tuwen', content: Object.fromEntries(Object.entries(cardValues).filter(([, value]) => value.trim()).map(([key, value]) => [key, value.trim()])) }
        if (mentions.length) payload.mentions = mentions
        if (quote?.message_id) payload.reply_to = quote.message_id
      } else if (hasFile) {
        const [file] = pick('file')
        if (file) payload.files = [file]
      } else {
        if (mode === 'markdown') payload.markdown = markdown
        else if (text.trim()) payload.text = text.trim()
        const images = encoded.filter((item) => item.kind === 'image').map((item) => item.data)
        if (images.length) payload.images = images
        const videos = pick('video')
        if (videos.length) payload.videos = videos
        const voices = pick('voice')
        if (voices.length) payload.voices = voices
        if (mentions.length) payload.mentions = mentions
        if (quote?.message_id) payload.reply_to = quote.message_id
      }

      const ok = await onSend(payload)
      if (ok) reset()
    } catch (error) {
      setLocalError(getApiErrorMessage(error, '读取附件失败，请重新选择'))
    } finally {
      sendingRef.current = false
      setSending(false)
    }
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
      event.preventDefault()
      void submit()
    }
  }

  const renderAttachments = (showKind: boolean) => attachments.length > 0 && (
    <div className="flex flex-wrap gap-1">
      {attachments.map((item) => <span key={item.id}
        className="inline-flex max-w-[200px] items-center gap-1 rounded bg-muted px-1.5 py-0.5 text-2xs" title={sizeText(item.file.size)}>
        {showKind && <span className="shrink-0 text-muted-foreground">{ATTACHMENT_LABEL[item.kind]}</span>}
        <span className="truncate">{item.name}</span>
        <button type="button" title="移除附件" disabled={sending} onClick={() => removeAttachment(item.id)}><X className="h-3 w-3" /></button>
      </span>)}
    </div>
  )

  const filteredMembers = memberList.filter((member) => {
    const keyword = memberFilter.trim().toLowerCase()
    if (!keyword) return true
    const name = (member.card || member.nickname || '').toLowerCase()
    return name.includes(keyword) || member.user_id.toLowerCase().includes(keyword)
  })

  if (!target || !bot) {
    return (
      <div className="flex min-h-[96px] items-center justify-center rounded-lg border border-dashed border-border/60 bg-muted/20 p-4 text-sm text-muted-foreground">
        选择一个会话后即可发送消息
      </div>
    )
  }

  return (
    <div className="border-t border-border/60 px-3 pb-3 pt-2">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <TabButtonGroup options={MODES} value={mode} onValueChange={(value) => setMode(value as Mode)} size="sm" scrollOnMobile />
        <span className={cn('ml-auto text-2xs text-muted-foreground', mode === 'plain' && 'hidden md:inline')}>{TIPS[mode]}</span>
      </div>
      {(sendError || localError) && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          <div className="flex items-start gap-1.5">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <div className="min-w-0 flex-1">
              <p className="break-words">{sendError || localError}</p>
              {sendUnknown && sendError && (
                <p className="mt-1 opacity-80">
                  发送结果未知：请先刷新并确认历史，避免重复发送；本页不会自动重试。
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      {!sendCapable && (
        <div className="rounded-md border border-border/60 bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          当前 Bot 不支持发送消息，只能查看历史。
        </div>
      )}

      {quote && (
        <div className="flex items-start gap-2 rounded-md border-l-2 border-primary/50 bg-muted/50 px-2.5 py-1.5 text-xs">
          <Quote className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
          <div className="min-w-0 flex-1">
            <span className="font-medium">{quoteSender(quote)}</span>
            <span className="ml-1.5 text-muted-foreground">{quotePreview(quote)}</span>
          </div>
          <button
            type="button"
            className="shrink-0 text-muted-foreground hover:text-foreground"
            onClick={() => setQuoteState(null)}
            aria-label="取消引用"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {mentions.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {mentions.map((item) => (
            <span
              key={item.user_id}
              className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-2xs text-primary"
            >
              @{item.name || item.user_id}
              <button
                type="button"
                aria-label={`取消 @${item.name || item.user_id}`}
                onClick={() => setMentions((current) => current.filter((row) => row.user_id !== item.user_id))}
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}

      {mode === 'card' ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-2xs text-muted-foreground">tuwen</span>
            <span className="text-2xs text-muted-foreground">图文卡片 · 留空的字段不会发出去</span>
          </div>
          <div className="space-y-1.5">
            {CARD_FIELDS.map((field) => <div key={field.key} className="flex items-center gap-2">
              <span className="w-[74px] shrink-0 font-mono text-2xs text-muted-foreground">{field.key}</span>
              <Input value={cardValues[field.key] || ''} onChange={(event) => setCardValues((current) => ({ ...current, [field.key]: event.target.value }))}
                placeholder={field.placeholder} className="h-7 text-xs" disabled={sending || !sendCapable} />
            </div>)}
          </div>
        </div>
      ) : mode === 'rich' ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="sm" className="h-7 px-2 text-xs"
              onClick={() => mediaInput.current?.click()} disabled={sending || !sendCapable}>
              <FileUp className="mr-1 h-3.5 w-3.5" />选择文件
            </Button>
            <span className="text-2xs text-muted-foreground">图片 / 视频 / 音频 / 其它文件都行，按类型自动选段</span>
          </div>
          {renderAttachments(true)}
        </div>
      ) : (
        <Textarea ref={textareaRef} value={body}
          onChange={(event) => mode === 'markdown' ? setMarkdown(event.target.value) : setText(event.target.value)}
          onKeyDown={onKeyDown}
          onPaste={(event) => {
            const picked = Array.from(event.clipboardData.items).filter((item) => item.type.startsWith('image/'))
              .map((item) => item.getAsFile()).filter((file): file is File => file !== null)
            if (picked.length) { event.preventDefault(); addFiles('image', picked) }
          }}
          disabled={sending || !sendCapable || hasFile}
          placeholder={mode === 'markdown' ? '## 标题\n\n支持 **加粗**、列表、表格、代码块' : '输入消息，Enter 发送，Shift+Enter 换行；可粘贴或选择图片'}
          className={mode === 'markdown' ? 'min-h-[72px] resize-y font-mono text-xs' : 'min-h-[64px] resize-y text-sm'}
        />
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {(mode === 'plain' || mode === 'markdown') && <>
          <Button type="button" variant="ghost" size="sm" className="h-7 px-2" title="选择图片"
            disabled={sending || !sendCapable || hasFile} onClick={() => imageInput.current?.click()}>
            <ImagePlus className="h-4 w-4" />
          </Button>
          {renderAttachments(false)}
        </>}
        {(mentions.length > 0 || quote || mode === 'rich') && isGroup && <Button type="button" variant="ghost" size="sm"
          className="h-7 px-2" title="选择要 @ 的成员" disabled={sending || !sendCapable || hasFile} onClick={() => void openMentions()}>
          <AtSign className="h-4 w-4" />
        </Button>}
        <div className="ml-auto flex items-center gap-2">
          <span className="text-2xs text-muted-foreground">
            {mentions.length > 0 && `@ ${mentions.length} 人 · `}
            {mode !== 'card' && attachments.length > 0 && `${attachments.length} 个附件`}
          </span>
          <Button type="button" size="sm" className="h-8" disabled={!canSend} onClick={() => void submit()}>
            {sending ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-1 h-3.5 w-3.5" />}发送
          </Button>
        </div>
      </div>
      <input ref={imageInput} type="file" accept="image/*" multiple className="hidden" onChange={onPick('image')} />
      <input ref={mediaInput} type="file" multiple className="hidden" onChange={(event) => {
        const picked = Array.from(event.target.files || [])
        const kinds = new Set(picked.map(classifyFile))
        if (kinds.has('file') && (kinds.size > 1 || picked.length > 1 || attachments.length > 0)) {
          toast.error('普通文件需单独发送，不能与其它附件混发')
        } else {
          for (const kind of kinds) addFiles(kind, picked.filter((file) => classifyFile(file) === kind))
        }
        event.target.value = ''
      }} />

      <Dialog open={mentionOpen} onOpenChange={setMentionOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>选择要 @ 的成员</DialogTitle>
            <DialogDescription>最多同时 @ 10 人，可与文本、图片一起发送。</DialogDescription>
          </DialogHeader>
          <Input
            value={memberFilter}
            onChange={(event) => setMemberFilter(event.target.value)}
            placeholder="搜索昵称、群名片或 QQ 号"
          />
          {memberLoading && (
            <div className="flex items-center justify-center py-8 text-sm text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              正在加载群成员…
            </div>
          )}
          {memberError && !memberLoading && (
            <div className="rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {memberError}
            </div>
          )}
          {!memberLoading && !memberError && (
            <div className="max-h-[50vh] space-y-1 overflow-y-auto">
              {filteredMembers.length === 0 && (
                <p className="py-6 text-center text-sm text-muted-foreground">没有匹配的成员</p>
              )}
              {filteredMembers.map((member) => {
                const selected = mentions.some((item) => item.user_id === member.user_id)
                return (
                  <button
                    key={member.user_id}
                    type="button"
                    className={cn(
                      'flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors',
                      selected ? 'bg-primary/10' : 'hover:bg-muted/70',
                    )}
                    onClick={() => addMention(member)}
                  >
                    <span className="min-w-0">
                      <span className="block truncate">
                        {member.card || member.nickname || member.user_id}
                      </span>
                      <span className="block text-2xs text-muted-foreground">
                        {member.user_id}
                        {member.role
                          ? ` · ${member.role === 'owner' ? '群主' : member.role === 'admin' ? '管理员' : '成员'}`
                          : ''}
                      </span>
                    </span>
                    {selected && <span className="shrink-0 text-2xs text-primary">已选</span>}
                  </button>
                )
              })}
            </div>
          )}
          <div className="flex justify-end">
            <Button type="button" size="sm" onClick={() => setMentionOpen(false)}>
              完成
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
})

export default Composer
