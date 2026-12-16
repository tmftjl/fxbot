import { memo, useMemo, useState } from 'react'
import {
  AtSign,
  Bot,
  Code2,
  Copy,
  CornerUpLeft,
  MoreHorizontal,
  Quote,
  RotateCcw,
  Undo2,
} from 'lucide-react'
import { toast } from 'sonner'

import { ChatAvatar } from './ChatAvatar'
import { Badge } from '@/components/ui/badge'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'
import type { BotOpsBot, BotOpsMessage, MsgSeg } from '@/lib/api/botops'
import { SegmentView } from './SegmentView'

interface MessageRowProps {
  message: BotOpsMessage
  bot: BotOpsBot | null
  isGroup: boolean
  highlighted?: boolean
  onQuote: (message: BotOpsMessage) => void
  onMention: (message: BotOpsMessage) => void
  onRecall: (message: BotOpsMessage) => void
  onJumpReply: (message: BotOpsMessage) => void
  onOpenForward: (seg: Extract<MsgSeg, { type: 'forward' }>, message: BotOpsMessage) => void
  onMediaLoad?: () => void
}

const ROLE_LABELS: Record<string, string> = {
  owner: '群主',
  admin: '管理员',
  member: '成员',
}

function senderId(message: BotOpsMessage): string {
  return message.sender?.id || message.user_id || ''
}

function senderName(message: BotOpsMessage): string {
  return message.sender?.name || message.user_name || senderId(message) || '未知用户'
}

function avatarOf(message: BotOpsMessage, bot: BotOpsBot | null): string {
  if (message.direction === 'out') return bot?.avatar || ''
  if (message.sender?.avatar) return message.sender.avatar
  const id = senderId(message)
  const platform = bot?.platform || message.platform || ''
  if (!id) return ''
  if (platform.startsWith('onebot')) {
    return `https://q1.qlogo.cn/g?b=qq&nk=${encodeURIComponent(id)}&s=100`
  }
  if (platform === 'qq' && bot?.bot_id) {
    return `https://q.qlogo.cn/qqapp/${encodeURIComponent(bot.bot_id)}/${encodeURIComponent(id)}/100`
  }
  return ''
}

function initialOf(name: string): string {
  const text = (name || '?').trim()
  const cleaned = text.replace(/^[^\p{L}\p{N}]+/u, '')
  return (cleaned || text || '?').slice(0, 1).toUpperCase()
}

function timestampOf(message: BotOpsMessage): number {
  return Number(message.timestamp ?? message.created_at ?? 0)
}

function formatTime(value: number): string {
  if (!value) return ''
  const date = new Date(value * 1000)
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function plainText(message: BotOpsMessage): string {
  const segments = Array.isArray(message.segments) ? message.segments : []
  const parts = segments
    .filter((seg) => seg.type !== 'reply')
    .map((seg) => {
      switch (seg.type) {
        case 'text':
          return seg.text
        case 'markdown':
          return seg.content
        case 'card':
          return [seg.content.title, seg.content.description, seg.content.url].filter(Boolean).join(' ')
        case 'mention':
          return `@${seg.user_id === 'all' ? '全体成员' : seg.name || seg.user_id}`
        case 'face':
          return seg.text
        case 'image':
          return '[图片]'
        case 'video':
          return '[视频]'
        case 'voice':
          return '[语音]'
        case 'file':
          return `[文件] ${seg.name || ''}`.trim()
        case 'forward':
          return '[合并转发]'
        default:
          return ''
      }
    })
    .filter(Boolean)
  return parts.join(' ').trim() || (message.text || '').trim()
}

export const MessageRow = memo(function MessageRow({
  message,
  bot,
  isGroup,
  highlighted,
  onQuote,
  onMention,
  onRecall,
  onJumpReply,
  onOpenForward,
  onMediaLoad,
}: MessageRowProps) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [rawOpen, setRawOpen] = useState(false)
  const name = senderName(message)
  const avatar = avatarOf(message, bot)
  const userId = senderId(message)
  const out = message.direction === 'out'
  const recalled = !!message.recalled
  const segments = useMemo(
    () => (Array.isArray(message.segments) ? message.segments : []),
    [message.segments],
  )
  const replySegments = segments.filter(
    (seg): seg is Extract<MsgSeg, { type: 'reply' }> => seg.type === 'reply',
  )
  const bodySegments = segments.filter((seg) => seg.type !== 'reply')
  const hasMedia = bodySegments.some((seg) =>
    ['image', 'video', 'voice', 'file'].includes(seg.type),
  )
  const canQuote = !!message.message_id && !recalled
  const canMention = isGroup && !out && !!userId && !recalled
  const canRecall = !!message.message_id && !!message.can_recall && !recalled
  const replySegment = replySegments.find((seg) => !!(seg.message_id || seg.text))
  const canJump =
    !!replySegment ||
    (!!message.reply && !!(message.reply.message_id || message.reply.msg_idx))
  const role = message.sender?.role || ''
  const roleLabel = role ? ROLE_LABELS[role] || role : ''

  const copy = async () => {
    const content = plainText(message)
    if (!content) {
      toast.info('这条消息没有可复制的文本')
      return
    }
    try {
      await navigator.clipboard.writeText(content)
      toast.success('已复制消息内容')
    } catch {
      toast.error('复制失败，请手动选择文本')
    }
  }

  return (
    <div
      data-message-id={message.id}
      className={cn(
        'group flex gap-2 rounded-lg px-3 py-2 transition-colors',
        out && 'flex-row-reverse',
        recalled && 'opacity-60',
        highlighted && 'bg-primary/10 ring-1 ring-inset ring-primary/20',
      )}
      onContextMenu={(event) => {
        event.preventDefault()
        setMenuOpen(true)
      }}
    >
      <ChatAvatar src={avatar} name={name} className="mt-0.5 h-8 w-8">
          {out ? <Bot className="h-4 w-4" /> : initialOf(name)}
      </ChatAvatar>

      <div className={cn('min-w-0 max-w-[min(80%,760px)]', out && 'flex flex-col items-end')}>
        <div className={cn('mb-0.5 flex max-w-full items-center gap-1.5 text-2xs text-muted-foreground', out && 'flex-row-reverse')}>
          <span className="max-w-[180px] truncate font-medium text-foreground/80">
            {out && bot?.name ? bot.name : name}
          </span>
          {roleLabel && (
            <Badge variant="outline" className="px-1 py-0 text-2xs font-normal">
              {roleLabel}
            </Badge>
          )}
          <span className="shrink-0">{formatTime(timestampOf(message))}</span>
          {recalled && (
            <Badge variant="secondary" className="px-1 py-0 text-2xs font-normal">
              已撤回
            </Badge>
          )}
          {message.media_expired && (
            <Badge variant="outline" className="px-1 py-0 text-2xs font-normal text-muted-foreground">
              媒体已过期
            </Badge>
          )}
          <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                aria-label="消息操作"
                className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-muted-foreground opacity-100 transition-opacity hover:bg-muted focus-visible:opacity-100 data-[state=open]:opacity-100 lg:opacity-0 lg:group-hover:opacity-100"
              >
                <MoreHorizontal className="h-3.5 w-3.5" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align={out ? 'end' : 'start'} className="w-44">
              <DropdownMenuItem disabled={!canQuote} onSelect={() => onQuote(message)}>
                <Quote className="mr-2 h-3.5 w-3.5" />
                引用
              </DropdownMenuItem>
              <DropdownMenuItem disabled={!canMention} onSelect={() => onMention(message)}>
                <AtSign className="mr-2 h-3.5 w-3.5" />
                @ {name}
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => void copy()}>
                <Copy className="mr-2 h-3.5 w-3.5" />
                复制
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => setRawOpen(true)}>
                <Code2 className="mr-2 h-3.5 w-3.5" />
                查看原始消息
              </DropdownMenuItem>
              <DropdownMenuItem disabled={!canJump} onSelect={() => onJumpReply(message)}>
                <CornerUpLeft className="mr-2 h-3.5 w-3.5" />
                跳转引用
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                disabled={!canRecall}
                className="text-destructive focus:text-destructive"
                onSelect={() => onRecall(message)}
              >
                <Undo2 className="mr-2 h-3.5 w-3.5" />
                {message.message_id ? '撤回消息' : '撤回（缺少消息 ID）'}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>

        <div
          className={cn(
            'w-fit max-w-full text-sm leading-relaxed',
            (!hasMedia || replySegments.length > 0) && 'rounded-2xl px-3 py-2.5',
            (!hasMedia || replySegments.length > 0) &&
              (out ? 'border border-primary/20 bg-primary/10' : 'border border-border/40 bg-muted/50'),
          )}
        >
          {replySegments.length > 0 && (
            <div
              className={cn(
                'mb-2 space-y-1',
                bodySegments.length > 0 ? 'w-0 min-w-full' : 'w-full',
              )}
            >
              {replySegments.map((seg, index) => (
                <SegmentView
                  key={`reply-${index}`}
                  seg={{ ...seg, timestamp: seg.timestamp || message.reply?.timestamp,
                    segments: seg.segments || message.reply?.segments }}
                  onJumpReply={() => onJumpReply(message)}
                  onOpenForward={(forward) => onOpenForward(forward, message)}
                  onMediaLoad={onMediaLoad}
                />
              ))}
            </div>
          )}
          {bodySegments.length > 0 ? (
            <div className="min-w-0 max-w-full whitespace-pre-wrap break-words">
              {bodySegments.map((seg, index) => {
                const actual =
                  seg.type === 'forward' && !seg.id && message.forward_id
                    ? { ...seg, id: message.forward_id }
                    : seg
                return (
                  <SegmentView
                    key={`${seg.type}-${index}`}
                    seg={actual}
                    onOpenForward={(forward) => onOpenForward(forward, message)}
                    onJumpReply={() => onJumpReply(message)}
                    onMediaLoad={onMediaLoad}
                  />
                )
              })}
            </div>
          ) : (
            <span className="text-xs text-muted-foreground">
              {recalled ? '消息已撤回' : message.text || '[消息]'}
            </span>
          )}
          {message.chat_record && (
            <div className="mt-1 flex items-center gap-1 text-2xs text-muted-foreground">
              <RotateCcw className="h-3 w-3" />
              聊天记录
            </div>
          )}
        </div>
      </div>

      <Dialog open={rawOpen} onOpenChange={setRawOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>原始消息</DialogTitle>
            <DialogDescription>
              消息 #{message.id} · revision {message.revision}
            </DialogDescription>
          </DialogHeader>
          <pre className="max-h-[65vh] overflow-auto rounded-md bg-muted/60 p-3 text-xs leading-relaxed">
            {rawOpen ? JSON.stringify(message, null, 2) : null}
          </pre>
        </DialogContent>
      </Dialog>
    </div>
  )
})
