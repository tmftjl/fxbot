import { memo, useEffect, useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  Download,
  FileText,
  ImageOff,
  Mic,
  ArrowUpToLine,
  MessagesSquare,
  Quote,
} from 'lucide-react'

import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import type { MsgSeg } from '@/lib/api/botops'

interface SegmentViewProps {
  seg: MsgSeg
  /** 引用块中按小尺寸渲染媒体。 */
  compact?: boolean
  /** 合并转发：只读取并展示详情，不提供发送。 */
  onOpenForward?: (seg: Extract<MsgSeg, { type: 'forward' }>) => void
  /** 点击引用段时跳转到原消息（若已加载）。 */
  onJumpReply?: (seg: Extract<MsgSeg, { type: 'reply' }>) => void
  /** 图片/视频加载后可能改变高度，用于保持滚动锚点。 */
  onMediaLoad?: () => void
}

const MEDIA_LABEL: Record<'image' | 'video' | 'voice' | 'file', string> = {
  image: '图片',
  video: '视频',
  voice: '语音',
  file: '文件',
}

export const DISPLAY_TEXT_MAX_CHARS = 40
const DISPLAY_TEXT_BREAK_CHARS = new Set(Array.from(' \t/、，。；：,.;:!?！？）)】]'))

/** 展示层按最长字符数折行，优先在空格或标点处断开。 */
export function wrapDisplayText(text: string, limit = DISPLAY_TEXT_MAX_CHARS): string {
  if (!text || limit <= 0) return text
  const result: string[] = []
  for (const original of text.split('\n')) {
    let chars = Array.from(original)
    if (chars.length <= limit) {
      result.push(original)
      continue
    }
    while (chars.length > limit) {
      let cut = limit
      for (let index = limit - 1; index >= Math.floor(limit / 2); index -= 1) {
        if (DISPLAY_TEXT_BREAK_CHARS.has(chars[index])) {
          cut = index + 1
          break
        }
      }
      const part = chars.slice(0, cut)
      while (part.length && /\s/.test(part[part.length - 1])) part.pop()
      result.push(part.join(''))
      chars = chars.slice(cut)
      while (chars.length && /\s/.test(chars[0])) chars.shift()
    }
    if (chars.length) result.push(chars.join(''))
  }
  return result.join('\n')
}

function sizeText(size?: number): string {
  if (size === undefined || size < 0) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  if (size < 1024 * 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  return `${(size / 1024 / 1024 / 1024).toFixed(1)} GB`
}

function Expired({ label, expired = false }: { label: string; expired?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-dashed border-border/70 bg-muted/40 px-2 py-1 text-xs text-muted-foreground">
      <ImageOff className="h-3.5 w-3.5" />
      {label}{expired ? '缓存已过期' : '暂无可用预览'}
    </span>
  )
}

function ImageSegmentView({
  seg,
  onMediaLoad,
}: {
  seg: Extract<MsgSeg, { type: 'image' }>
  compact?: boolean
  onMediaLoad?: () => void
}) {
  const sources = useMemo(
    () => Array.from(new Set([seg.thumb, seg.src].filter((item): item is string => !!item))),
    [seg.src, seg.thumb],
  )
  const [attempt, setAttempt] = useState(0)
  const [preview, setPreview] = useState(false)
  const [naturalWidth, setNaturalWidth] = useState(0)

  useEffect(() => {
    setAttempt(0)
    setPreview(false)
    setNaturalWidth(0)
  }, [seg.src, seg.thumb])

  if (!seg.src) return <Expired label="图片" expired={seg.expired} />
  if (attempt >= sources.length) return <Expired label="图片" />

  const source = sources[attempt] ?? seg.src
  const maxWidth = 240

  return (
    <>
      <button
        type="button"
        data-seg-image={seg.src}
        className="my-0.5 block overflow-hidden rounded-lg text-left"
        style={{ width: Math.min(naturalWidth || seg.width || maxWidth, maxWidth), maxWidth: '100%' }}
        onClick={() => setPreview(true)}
        title="点击查看大图"
      >
        <img
          src={source}
          alt={seg.thumb ? '图片缩略图' : '图片消息'}
          loading="lazy"
          decoding="async"
          className="block h-auto w-full max-w-full"
          width={seg.width}
          height={seg.height}
          referrerPolicy="no-referrer"
          onLoad={(event) => {
            setNaturalWidth(event.currentTarget.naturalWidth)
            onMediaLoad?.()
          }}
          onError={() => {
            setAttempt((value) => value + 1)
            onMediaLoad?.()
          }}
        />
      </button>
      <Dialog open={preview} onOpenChange={setPreview}>
        <DialogContent
          className="w-fit max-w-[92vw] p-2 sm:p-2 [&>button]:right-2 [&>button]:top-2 [&>button]:rounded-full [&>button]:bg-background/85 [&>button]:p-1 [&>button]:opacity-100 [&>button]:shadow-sm"
          onContextMenu={(event) => event.stopPropagation()}
        >
          <DialogTitle className="sr-only">图片预览</DialogTitle>
          <DialogDescription className="sr-only">按 Esc 或点击遮罩关闭</DialogDescription>
          <img
            src={seg.src}
            referrerPolicy="no-referrer"
            alt="图片消息"
            className="mx-auto block max-h-[80vh] w-auto max-w-[min(92vw,56rem)] object-contain"
          />
        </DialogContent>
      </Dialog>
    </>
  )
}

function VideoSegmentView({
  seg,
  onMediaLoad,
}: {
  seg: Extract<MsgSeg, { type: 'video' }>
  onMediaLoad?: () => void
}) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [seg.src])
  if (!seg.src) return <Expired label="视频" />
  if (failed) return <MediaLink src={seg.src} label="在新窗口打开视频" />
  return (
    <div className="my-1">
      <video
        src={seg.src}
        controls
        preload="metadata"
        className="block max-h-[300px] max-w-full rounded-lg bg-black"
        onLoadedMetadata={onMediaLoad}
        onError={() => {
          setFailed(true)
          onMediaLoad?.()
        }}
      />
      {seg.name && (
        <span className="mt-1 block text-2xs text-muted-foreground">
          {seg.name}
          {seg.size !== undefined ? ` · ${sizeText(seg.size)}` : ''}
        </span>
      )}
    </div>
  )
}

function VoiceSegmentView({ seg }: { seg: Extract<MsgSeg, { type: 'voice' }> }) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [seg.src])
  if (!seg.src) return <Expired label="语音" />
  if (failed) return <MediaLink src={seg.src} label="在新窗口打开语音" />
  return (
    <div className="my-1 flex items-center gap-2">
      <Mic className="h-4 w-4 shrink-0 text-muted-foreground" />
      <audio
        src={seg.src}
        controls
        preload="none"
        className="h-9 max-w-[260px]"
        onError={() => setFailed(true)}
      />
    </div>
  )
}

function FileSegmentView({ seg }: { seg: Extract<MsgSeg, { type: 'file' }> }) {
  const label = seg.name || '文件'
  if (!seg.src) {
    return (
      <span className="inline-flex items-center gap-2 rounded-md border border-dashed border-border/70 bg-muted/40 px-2 py-1.5 text-xs text-muted-foreground">
        <FileText className="h-4 w-4" />
        <span className="max-w-[220px] truncate">{label}</span>
        <span>已失效</span>
      </span>
    )
  }
  return (
    <a
      href={seg.src}
      target="_blank"
      rel="noopener noreferrer"
      referrerPolicy="no-referrer"
      download={seg.name || undefined}
      className="inline-flex items-center gap-2 rounded-md border border-border/60 bg-background/70 px-2 py-1.5 text-xs text-foreground transition-colors hover:border-primary/40 hover:bg-primary/5"
    >
      <FileText className="h-4 w-4 shrink-0 text-primary" />
      <span className="min-w-0">
        <span className="block max-w-[220px] truncate font-medium">{label}</span>
        <span className="block text-2xs text-muted-foreground">
          {sizeText(seg.size) || '点击下载'}
        </span>
      </span>
      <Download className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
    </a>
  )
}

function MediaLink({ src, label }: { src: string; label: string }) {
  return <a href={src} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer"
    className="my-1 block text-xs text-primary underline">{label}</a>
}

const markdownComponents = {
  a: ({ children, href }: { children?: React.ReactNode; href?: string }) =>
    <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
  img: ({ src, alt }: { src?: string; alt?: string }) => {
    const dimensions = [...(alt || '').matchAll(/#(\d+)px/g)].map((match) => Number(match[1]))
    return <img src={src} alt={alt || ''} loading="lazy" decoding="async" referrerPolicy="no-referrer"
      style={{ width: dimensions[0], height: dimensions[1] }} className="h-auto max-h-80 max-w-full rounded" />
  },
}
type MarkdownNode = { type: string; value?: string; children?: MarkdownNode[] }
function remarkSoftBreaks() {
  return (tree: MarkdownNode) => {
    const visit = (node: MarkdownNode) => {
      if (!node.children) return
      node.children = node.children.flatMap((child) => {
        if (child.type === 'text' && child.value?.includes('\n')) {
          return child.value.split(/\r?\n/).flatMap((value, index) =>
            index ? [{ type: 'break' }, { type: 'text', value }] : [{ type: 'text', value }])
        }
        visit(child)
        return [child]
      })
    }
    visit(tree)
  }
}
const markdownPlugins = [remarkGfm, remarkSoftBreaks]

function replyTime(timestamp?: number): string {
  if (!timestamp) return ''
  const date = new Date(timestamp * 1000)
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}:${String(date.getSeconds()).padStart(2, '0')}`
}

function MarkdownSegment({ content, template }: { content: string; template?: unknown }) {
  const [command, setCommand] = useState('')
  const source = useMemo(() => content
    .replace(/\[([^\]\n]+)\]\(mqqapi:\/\/aio\/inlinecmd\?([^\n)]+)\)/g,
      (_all, label: string, query: string) => `[${label}](#inlinecmd:${encodeURIComponent(new URLSearchParams(query).get('command') || '')})`), [content])
  if (!content) return <details className="my-1 text-xs"><summary>Markdown 模板</summary>
    <pre className="max-h-40 overflow-auto whitespace-pre-wrap">{JSON.stringify(template, null, 2)}</pre></details>
  return <div className="prose prose-sm my-1 min-w-0 max-w-full break-words dark:prose-invert"
    onClick={(event) => {
      const href = (event.target as HTMLElement).closest('a')?.getAttribute('href') || ''
      if (!href.startsWith('#inlinecmd:')) return
      event.preventDefault()
      setCommand(decodeURIComponent(href.slice('#inlinecmd:'.length)))
    }}>
    <ReactMarkdown remarkPlugins={markdownPlugins} components={markdownComponents}>{source}</ReactMarkdown>
    <Dialog open={!!command} onOpenChange={(open) => !open && setCommand('')}>
      <DialogContent><DialogTitle>内联命令</DialogTitle><DialogDescription>按钮携带的命令内容</DialogDescription>
        <pre className="whitespace-pre-wrap break-all">{command}</pre></DialogContent>
    </Dialog>
  </div>
}

function forwardSummary(parts: MsgSeg[]): string {
  return parts.map((part) => {
    switch (part.type) {
      case 'text': return part.text
      case 'markdown': return part.content.replace(/[#*_`]/g, '')
      case 'mention': return `@${part.name || part.user_id}`
      case 'image': return '[图片]'
      case 'video': return '[视频]'
      case 'voice': return '[语音]'
      case 'file': return `[文件] ${part.name || ''}`
      case 'forward': return '[聊天记录]'
      default: return '[消息]'
    }
  }).join('').replace(/\s+/g, ' ').trim()
}

function forwardAvatarUrl(userId?: string, explicit?: string): string {
  if (explicit) return explicit
  if (userId && /^\d{5,}$/.test(userId)) {
    return `https://q1.qlogo.cn/g?b=qq&nk=${encodeURIComponent(userId)}&s=100`
  }
  return ''
}

export function ForwardAvatar({
  name,
  userId,
  avatar,
  className,
}: {
  name?: string
  userId?: string
  avatar?: string
  className?: string
}) {
  const [failed, setFailed] = useState(false)
  const src = forwardAvatarUrl(userId, avatar)
  const initial = (name || userId || '聊').trim().slice(0, 1) || '聊'
  return (
    <div
      className={cn(
        'relative flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-muted text-xs text-muted-foreground',
        className,
      )}
    >
      <span>{initial}</span>
      {src && !failed && (
        <img
          src={src}
          alt={name || '头像'}
          referrerPolicy="no-referrer"
          className="absolute inset-0 h-full w-full object-cover"
          onError={() => setFailed(true)}
        />
      )}
    </div>
  )
}

function ForwardSegment({ seg, onOpenForward }: {
  seg: Extract<MsgSeg, { type: 'forward' }>
  onOpenForward?: SegmentViewProps['onOpenForward']
}) {
  const [open, setOpen] = useState(false)
  const items = (seg.items || []).filter((row) => row.length > 0)
  const embedded = items.length > 0
  const enabled = embedded || (!!seg.id && !!onOpenForward)
  const authors = seg.authors || []
  const userIds = seg.user_ids || []
  const avatars = seg.avatars || []
  const named = [...new Set(authors.filter(Boolean))]
  const title = named.length === 1 ? `${named[0]}的聊天记录` : '群聊的聊天记录'
  const hasMeta = authors.some(Boolean) || userIds.some(Boolean)
  return <>
    <button type="button" disabled={!enabled}
      onClick={() => {
        if (seg.id && onOpenForward && (!embedded || !hasMeta)) onOpenForward(seg)
        else if (embedded) setOpen(true)
      }}
      className="my-1 block w-[280px] max-w-full overflow-hidden rounded-xl border border-border/50 bg-card text-left shadow-sm disabled:opacity-60">
      <div className="px-3.5 pb-3 pt-3">
        <div className="mb-2 truncate text-sm font-medium text-foreground">{title}</div>
        <div className="space-y-1 text-xs leading-relaxed text-muted-foreground">
          {items.slice(0, 3).map((row, index) => <p key={index} className="truncate">
            {authors[index] ? `${authors[index]}：` : ''}{forwardSummary(row)}
          </p>)}
          {!embedded && <p>{seg.expired ? '本地记录已释放' : '点击查看聊天记录'}</p>}
        </div>
      </div>
      <div className="flex items-center justify-between border-t border-border/40 px-3.5 py-1.5 text-[11px] text-muted-foreground">
        <span>聊天记录</span><span>{seg.count || items.length || ''}{seg.count || items.length ? ' 条' : ''}</span>
      </div>
    </button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="flex max-h-[85dvh] max-w-2xl flex-col gap-0 overflow-hidden p-0 sm:p-0">
        <div className="shrink-0 border-b px-5 py-4">
          <DialogTitle className="text-base">{title}</DialogTitle>
          <DialogDescription className="mt-1 text-xs">{seg.count || items.length} 条聊天记录</DialogDescription>
        </div>
        <div className="min-h-0 space-y-5 overflow-y-auto bg-muted/30 px-4 py-5">
          {items.map((row, index) => {
            const name = authors[index] || userIds[index] || '未知用户'
            return <div key={index} className="flex items-start gap-2.5">
              <ForwardAvatar name={name} userId={userIds[index]} avatar={avatars[index]} className="mt-0.5 h-8 w-8" />
              <div className="min-w-0 flex-1">
                <div className="mb-1 text-xs text-muted-foreground">{name}</div>
                <div className="w-fit max-w-full rounded-xl bg-card px-3 py-2 text-sm leading-relaxed">
                  {row.map((part, partIndex) => <SegmentView key={partIndex} seg={part} onOpenForward={onOpenForward} />)}
                </div>
              </div>
            </div>
          })}
        </div>
      </DialogContent>
    </Dialog>
  </>
}

type ButtonData = {
  id?: string; text?: string; data?: string; action?: number; style?: number
  render_data?: { label?: string; visited_label?: string; style?: number }
  action_data?: { type?: number; data?: string }
}
function ButtonSegment({ seg }: { seg: Extract<MsgSeg, { type: 'button' }> }) {
  const [selected, setSelected] = useState<ButtonData | null>(null)
  const content = seg.content || {}
  const keyboard = (content.keyboard || content) as { rows?: Array<{ buttons?: ButtonData[] } | ButtonData[]> }
  const rows = keyboard.rows || []
  if (seg.expired) return <span className="my-1 block text-xs text-muted-foreground">[按钮缓存已过期]</span>
  if (!rows.length) return <details className="my-1 text-xs"><summary>按钮消息</summary>
    <pre className="max-h-40 overflow-auto whitespace-pre-wrap">{JSON.stringify(seg.raw, null, 2)}</pre></details>
  const link = selected?.action_data?.type === 0 ? selected.action_data.data : selected?.action === 0 ? selected.data : ''
  return <div className="my-1 space-y-1.5">
    {rows.map((row, index) => <div key={index} className="flex flex-wrap gap-2">
      {(Array.isArray(row) ? row : row.buttons || []).map((button, buttonIndex) =>
        <button type="button" key={button.id || buttonIndex} onClick={() => setSelected(button)}
          className="min-w-0 flex-1 rounded border border-primary/40 px-3 py-1.5 text-xs text-primary hover:bg-primary/10">
          {button.render_data?.label || button.text || button.data || '按钮'}
        </button>)}
    </div>)}
    <Dialog open={selected !== null} onOpenChange={(open) => !open && setSelected(null)}>
      <DialogContent><DialogTitle>按钮数据</DialogTitle><DialogDescription>查看消息按钮携带的原始数据</DialogDescription>
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap">{JSON.stringify(selected, null, 2)}</pre>
        {link && /^https?:\/\//i.test(link) && <MediaLink src={link} label="打开链接" />}
      </DialogContent>
    </Dialog>
  </div>
}

export const SegmentView = memo(function SegmentView({
  seg,
  compact,
  onOpenForward,
  onJumpReply,
  onMediaLoad,
}: SegmentViewProps) {
  switch (seg.type) {
    case 'markdown':
      return <MarkdownSegment content={seg.content} template={seg.template} />
    case 'button':
      return <ButtonSegment seg={seg} />
    case 'ark': {
      const content = seg.content || {}
      const ark = (content.ark || content) as { template_id?: number; kv?: Array<{ key: string; value?: unknown; obj?: unknown }> }
      return <div className="my-1 rounded border bg-muted/30 p-2 text-xs">
        <strong>Ark 卡片{ark.template_id ? ` · ${ark.template_id}` : ''}</strong>
        {seg.expired ? <p>缓存已过期</p> : ark.kv?.length ? <dl>
          {ark.kv.map((item, index) => <div key={index} className="mt-1 break-all">
            <dt className="text-muted-foreground">{item.key}</dt><dd>{typeof item.value === 'string' ? item.value : JSON.stringify(item.value ?? item.obj)}</dd>
          </div>)}
        </dl> : <pre className="max-h-40 overflow-auto whitespace-pre-wrap">{JSON.stringify(content, null, 2)}</pre>}
      </div>
    }
    case 'card': {
      const content = <>
        {seg.content.pic_url && <img src={seg.content.pic_url} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer"
          className="max-h-48 w-full rounded-t-md object-cover" onLoad={onMediaLoad} />}
        <div className="space-y-1 p-3">
          {seg.content.title && <strong className="block text-sm">{seg.content.title}</strong>}
          {seg.content.description && <p className="whitespace-pre-wrap text-xs text-muted-foreground">{seg.content.description}</p>}
          {seg.content.url && <span className="block truncate text-xs text-primary">{seg.content.url}</span>}
        </div>
      </>
      return seg.content.url && /^https?:\/\//i.test(seg.content.url)
        ? <a href={seg.content.url} target="_blank" rel="noopener noreferrer" className="my-1 block max-w-[320px] overflow-hidden rounded-md border bg-background/60">{content}</a>
        : <div className="my-1 max-w-[320px] overflow-hidden rounded-md border bg-background/60">{content}</div>
    }
    case 'text':
      return <span className="whitespace-pre-wrap break-words">{wrapDisplayText(seg.text)}</span>
    case 'mention':
      return <span className="mx-0.5 rounded bg-primary/10 px-1 font-medium text-primary">
        @{seg.user_id === 'all' ? '全体成员' : seg.name || seg.user_id}
      </span>
    case 'reply': {
      const rawText = seg.text?.trim() || ''
      const forwardPart = (seg.segments || []).find((part) => part.type === 'forward')
      const recordMatch = rawText.match(/^\[?((?:群聊|QQ用户)的聊天记录|合并转发|聊天记录)\]?$/)
      const isChatRecord = Boolean(forwardPart) || Boolean(recordMatch)
      const recordTitle = (() => {
        if (forwardPart?.type === 'forward') {
          const named = [...new Set((forwardPart.authors || []).filter(Boolean))]
          return named.length === 1 ? `${named[0]}的聊天记录` : '群聊的聊天记录'
        }
        if (recordMatch) {
          const value = recordMatch[1]
          return value === '合并转发' || value === '聊天记录' ? '聊天记录' : value
        }
        return '聊天记录'
      })()
      return (
        <div className="w-full min-w-0 rounded-md bg-foreground/[0.045] px-2.5 py-1.5 text-left text-muted-foreground dark:bg-white/[0.07]">
          <button
            type="button"
            className="flex w-full min-w-0 items-start gap-2 text-left transition-colors hover:text-foreground"
            onClick={() => onJumpReply?.(seg)}
            title="跳转到原消息"
          >
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
              <Quote className="h-3 w-3" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="min-w-0 truncate text-2xs font-medium text-foreground/80">
                  {seg.user_name || '原消息'}
                </span>
                {!!seg.timestamp && (
                  <span className="shrink-0 text-2xs tabular-nums">{replyTime(seg.timestamp)}</span>
                )}
              </span>
              {isChatRecord ? (
                <span className="mt-0.5 flex items-center gap-1.5 text-xs leading-snug text-foreground/70">
                  <MessagesSquare className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  <span className="truncate">{recordTitle}</span>
                </span>
              ) : (
                <span className="mt-0.5 line-clamp-2 max-w-[320px] break-words text-xs leading-snug text-foreground/70">
                  {rawText || '引用了一条消息'}
                </span>
              )}
            </span>
            <ArrowUpToLine className="mt-0.5 h-3.5 w-3.5 shrink-0 text-foreground/60" />
          </button>
          {seg.segments?.filter((part) => !['reply', 'text', 'forward'].includes(part.type)).map((part, index) =>
            <SegmentView key={index} seg={part} compact onOpenForward={onOpenForward} onMediaLoad={onMediaLoad} />)}
        </div>
      )
    }
    case 'image':
      return <ImageSegmentView seg={seg} compact={compact} onMediaLoad={onMediaLoad} />
    case 'video':
      return <VideoSegmentView seg={seg} onMediaLoad={onMediaLoad} />
    case 'voice':
      return <VoiceSegmentView seg={seg} />
    case 'file':
      return <div className="my-1"><FileSegmentView seg={seg} /></div>
    case 'face':
      return <span className="text-base leading-none">{seg.text || '[表情]'}</span>
    case 'forward':
      return <ForwardSegment seg={seg} onOpenForward={onOpenForward} />
    case 'unknown':
      return <details className="my-1 text-xs text-muted-foreground"><summary>{seg.text || `[${seg.kind || '未知消息'}]`}</summary>
        <pre className="max-h-40 overflow-auto whitespace-pre-wrap">{JSON.stringify(seg.raw, null, 2)}</pre></details>
  }
})

export function mediaLabel(seg: MsgSeg): string {
  return seg.type in MEDIA_LABEL ? MEDIA_LABEL[seg.type as keyof typeof MEDIA_LABEL] : seg.type
}
