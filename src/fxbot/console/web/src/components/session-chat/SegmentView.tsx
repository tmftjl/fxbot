import { useEffect, useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ChevronRight,
  Download,
  FileText,
  ImageOff,
  Layers,
  Mic,
  Quote,
} from 'lucide-react'

import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import { getToken } from '@/lib/api/client'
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

function sizeText(size?: number): string {
  if (size === undefined || size < 0) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  if (size < 1024 * 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  return `${(size / 1024 / 1024 / 1024).toFixed(1)} GB`
}

function Expired({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-dashed border-border/70 bg-muted/40 px-2 py-1 text-xs text-muted-foreground">
      <ImageOff className="h-3.5 w-3.5" />
      {label}已失效或暂不可用
    </span>
  )
}

function ImageSegmentView({
  seg,
  compact,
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

  useEffect(() => {
    setAttempt(0)
    setPreview(false)
  }, [seg.src, seg.thumb])

  if (!seg.src) return <Expired label="图片" />
  if (attempt >= sources.length) return <Expired label="图片" />

  const source = sources[attempt] ?? seg.src
  const maxWidth = compact ? 160 : 320
  const width = seg.width && seg.width > 0 ? Math.min(seg.width, maxWidth) : compact ? 140 : 220
  // 没有尺寸时也预留比例，避免图片加载后撑高列表、破坏滚动锚点。
  const ratio = seg.width && seg.height && seg.width > 0 && seg.height > 0
    ? `${seg.width} / ${seg.height}`
    : '4 / 3'

  return (
    <>
      <button
        type="button"
        className="my-0.5 block overflow-hidden rounded-lg border border-border/40 bg-muted/30 text-left"
        style={{ width: `${width}px`, maxWidth: '100%', aspectRatio: ratio }}
        onClick={() => setPreview(true)}
        title="点击查看大图"
      >
        <img
          src={source}
          alt={seg.thumb ? '图片缩略图' : '图片消息'}
          loading="lazy"
          decoding="async"
          className="block h-full w-full object-contain"
          onLoad={onMediaLoad}
          onError={() => {
            setAttempt((value) => value + 1)
            onMediaLoad?.()
          }}
        />
      </button>
      <Dialog open={preview} onOpenChange={setPreview}>
        <DialogContent className="max-w-4xl p-2">
          <DialogTitle className="sr-only">图片预览</DialogTitle>
          <DialogDescription className="sr-only">按 Esc 或点击遮罩关闭</DialogDescription>
          <img
            src={seg.src}
            alt="图片消息"
            className="mx-auto max-h-[80vh] w-auto max-w-full object-contain"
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
  if (!seg.src || failed) return <Expired label="视频" />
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
  if (!seg.src || failed) return <Expired label="语音" />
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

export function SegmentView({
  seg,
  compact,
  onOpenForward,
  onJumpReply,
  onMediaLoad,
}: SegmentViewProps) {
  switch (seg.type) {
    case 'markdown':
      return <div className="prose prose-sm min-w-0 max-w-full break-words dark:prose-invert">
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
          a: ({ children, href }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
          img: ({ src, alt }) => <img src={src && /^https?:\/\//i.test(src) ? `/fxbot/botops/proxy?src=${encodeURIComponent(src)}&token=${encodeURIComponent(getToken())}` : undefined}
            alt={alt || ''} onLoad={onMediaLoad} className="max-h-80 max-w-full rounded" />,
        }}>{seg.content}</ReactMarkdown>
      </div>
    case 'card': {
      const content = <>
        {seg.content.pic_url && <img src={seg.content.pic_url} alt="" className="max-h-48 w-full rounded-t-md object-cover" onLoad={onMediaLoad} />}
        <div className="space-y-1 p-3">
          {seg.content.title && <strong className="block text-sm">{seg.content.title}</strong>}
          {seg.content.description && <p className="whitespace-pre-wrap text-xs text-muted-foreground">{seg.content.description}</p>}
          {seg.content.url && <span className="block truncate text-xs text-primary">{seg.content.url}</span>}
        </div>
      </>
      return seg.content.url && /^https?:\/\//i.test(seg.content.url)
        ? <a href={seg.content.url} target="_blank" rel="noopener noreferrer" className="block max-w-[320px] overflow-hidden rounded-md border bg-background/60">{content}</a>
        : <div className="max-w-[320px] overflow-hidden rounded-md border bg-background/60">{content}</div>
    }
    case 'text':
      return (
        <span className="min-w-0 max-w-full whitespace-pre-wrap break-words">{seg.text}</span>
      )

    case 'mention':
      return (
        <span className="rounded bg-primary/10 px-1 font-medium text-primary">
          @{seg.user_id === 'all' ? '全体成员' : seg.name || seg.user_id}
        </span>
      )

    case 'reply': {
      const name = seg.user_name || '原消息'
      const content = seg.text?.trim() || '引用了一条消息'
      return (
        <button
          type="button"
          className="flex w-full items-start gap-1.5 rounded-md border-l-2 border-primary/40 bg-muted/60 px-2 py-1 text-left text-2xs text-muted-foreground transition-colors hover:bg-muted"
          onClick={() => onJumpReply?.(seg)}
          title="跳转到原消息"
        >
          <Quote className="mt-0.5 h-3 w-3 shrink-0" />
          <span className="min-w-0">
            <span className="mr-1 font-semibold text-foreground/80">{name}</span>
            <span className="line-clamp-2 break-words">{content}</span>
          </span>
          <ChevronRight className="ml-auto mt-0.5 h-3 w-3 shrink-0 opacity-60" />
        </button>
      )
    }

    case 'image':
      return <ImageSegmentView seg={seg} compact={compact} onMediaLoad={onMediaLoad} />

    case 'video':
      return <VideoSegmentView seg={seg} onMediaLoad={onMediaLoad} />

    case 'voice':
      return <VoiceSegmentView seg={seg} />

    case 'file':
      return <FileSegmentView seg={seg} />

    case 'face':
      return <span className="text-base leading-none">{seg.text || '[表情]'}</span>

    case 'forward': {
      const count = seg.count && seg.count > 0 ? seg.count : undefined
      const enabled = !!seg.id && !!onOpenForward
      return (
        <button
          type="button"
          disabled={!enabled}
          onClick={() => onOpenForward?.(seg)}
          className={cn(
            'flex w-full max-w-[300px] items-center gap-2 rounded-lg border border-border/60 bg-background/70 px-2.5 py-2 text-left text-xs transition-colors',
            enabled ? 'hover:border-primary/40 hover:bg-primary/5' : 'opacity-60',
          )}
          title={enabled ? '展开合并转发详情' : '缺少转发 ID，无法展开'}
        >
          <Layers className="h-4 w-4 shrink-0 text-primary" />
          <span className="min-w-0">
            <span className="block font-medium">合并转发{count ? `（${count} 条）` : ''}</span>
            <span className="block text-2xs text-muted-foreground">
              {enabled ? '仅查看详情，控制台不提供发送合并转发' : '无法展开此转发'}
            </span>
          </span>
          <ChevronRight className="ml-auto h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        </button>
      )
    }

    default:
      return null
  }
}

export function mediaLabel(seg: MsgSeg): string {
  switch (seg.type) {
    case 'image':
    case 'video':
    case 'voice':
    case 'file':
      return MEDIA_LABEL[seg.type]
    case 'face':
      return seg.text || '表情'
    case 'forward':
      return '合并转发'
    case 'reply':
      return '引用'
    case 'mention':
      return `@${seg.name || seg.user_id}`
    default:
      return ''
  }
}
