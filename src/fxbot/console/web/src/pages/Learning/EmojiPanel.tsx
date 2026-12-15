import { useEffect, useRef, useState } from 'react'
import {
  Eye,
  ImagePlus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatBytes, formatTime, readFileDataUrl } from '@/components/memory/format'
import { Pager } from '@/components/memory/pager'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  learningApi,
  type ChatEmoji,
  type ChatEmojiCounts,
  type EmojiPatch,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 24

const STATUS_FILTERS: Array<{ key: string; label: string; countKey: keyof ChatEmojiCounts }> = [
  { key: '', label: '全部', countKey: 'all' },
  { key: 'registered', label: '已注册', countKey: 'registered' },
  { key: 'pending', label: '待审核 · 已识别', countKey: 'pending' },
  { key: 'unidentified', label: '待审核 · 未识别', countKey: 'unidentified' },
  { key: 'disabled', label: '已禁用', countKey: 'disabled' },
]

const FORMATS = ['', 'png', 'jpg', 'gif', 'webp', 'bmp']

const SORT_OPTIONS: Array<{ key: string; label: string; sort: string; order: string }> = [
  { key: 'newest', label: '最近加入', sort: 'created_at', order: 'desc' },
  { key: 'oldest', label: '最早加入', sort: 'created_at', order: 'asc' },
  { key: 'count', label: '发送最多', sort: 'count', order: 'desc' },
  { key: 'last_used', label: '最近使用', sort: 'last_used', order: 'desc' },
  { key: 'register_time', label: '注册时间', sort: 'register_time', order: 'desc' },
]

const STATUS_LABEL: Record<string, string> = {
  registered: '已注册',
  pending: '待审核 · 已识别',
  unidentified: '待审核 · 未识别',
  disabled: '已禁用',
}

function statusDotClass(status: string): string {
  if (status === 'registered') return 'bg-emerald-500'
  if (status === 'pending') return 'bg-amber-500'
  if (status === 'unidentified') return 'bg-yellow-400'
  return 'bg-muted-foreground'
}

export function EmojiPanel({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<ChatEmoji[]>([])
  const [total, setTotal] = useState(0)
  const [counts, setCounts] = useState<ChatEmojiCounts>({
    registered: 0,
    pending: 0,
    unidentified: 0,
    disabled: 0,
    all: 0,
  })
  const [status, setStatus] = useState('')
  const [format, setFormat] = useState('')
  const [sortKey, setSortKey] = useState('newest')
  const [searchDraft, setSearchDraft] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string[]>([])
  const [busy, setBusy] = useState(false)

  const [uploadOpen, setUploadOpen] = useState(false)
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploadPreview, setUploadPreview] = useState<string | null>(null)
  const [uploadDescription, setUploadDescription] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [detailHash, setDetailHash] = useState<string | null>(null)
  const [detailDraft, setDetailDraft] = useState('')
  const [detailTags, setDetailTags] = useState('')

  const [deleteTarget, setDeleteTarget] = useState<ChatEmoji | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [batchConfirm, setBatchConfirm] = useState(false)
  const [batchDeleting, setBatchDeleting] = useState(false)

  const sortOption = SORT_OPTIONS.find((item) => item.key === sortKey) ?? SORT_OPTIONS[0]

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await learningApi.listEmoji(tenant, {
        status,
        search,
        format,
        sort: sortOption.sort,
        order: sortOption.order,
        limit: PAGE_SIZE,
        offset,
      })
      setItems(result.items)
      setTotal(result.total)
      setCounts(result.counts)
      setSelected((prev) => prev.filter((hash) => result.items.some((row) => row.hash === hash)))
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载表情失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, status, format, sortKey, search, offset])

  const submitSearch = () => {
    setOffset(0)
    setSearch(searchDraft.trim())
  }

  const detailRow = detailHash ? items.find((row) => row.hash === detailHash) ?? null : null

  useEffect(() => {
    setDetailDraft(detailRow?.description ?? '')
    setDetailTags((detailRow?.tags ?? []).join(', '))
  }, [detailRow?.hash, detailRow?.description, detailRow?.tags])

  const toggleSelection = (hash: string) => {
    setSelected((prev) => (prev.includes(hash) ? prev.filter((item) => item !== hash) : [...prev, hash]))
  }

  const openUpload = () => {
    setUploadFile(null)
    setUploadPreview(null)
    setUploadDescription('')
    setUploadError(null)
    setUploadOpen(true)
  }

  const pickFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!file.type.startsWith('image/')) {
      setUploadFile(null)
      setUploadPreview(null)
      setUploadError('只能上传图片文件')
      return
    }
    if (file.size > 5 * 1024 * 1024) {
      setUploadFile(null)
      setUploadPreview(null)
      setUploadError('图片不能超过 5 MB')
      return
    }
    setUploadError(null)
    setUploadFile(file)
    try {
      setUploadPreview(await readFileDataUrl(file))
    } catch {
      setUploadError('读取文件失败，请重试')
    }
  }

  const submitUpload = async () => {
    if (!uploadFile || uploading) return
    setUploading(true)
    setUploadError(null)
    try {
      const content = uploadPreview ?? (await readFileDataUrl(uploadFile))
      const result = await learningApi.uploadEmoji(tenant, content, uploadDescription.trim())
      if (result.warning) toast.warning(result.warning)
      else toast.success('表情已入库')
      setUploadOpen(false)
      await load()
    } catch (uploadFailure) {
      setUploadError(getApiErrorMessage(uploadFailure, '上传表情失败'))
    } finally {
      setUploading(false)
    }
  }

  const patchEmoji = async (row: ChatEmoji, patch: EmojiPatch, message: string) => {
    if (busy) return
    setBusy(true)
    try {
      await learningApi.updateEmoji(tenant, row.hash, patch)
      toast.success(message)
      await load()
    } catch (patchError) {
      toast.error(getApiErrorMessage(patchError, '更新表情失败'))
    } finally {
      setBusy(false)
    }
  }

  const saveDescription = async () => {
    if (!detailRow) return
    const tags = detailTags
      .split(/[,，\s]+/)
      .map((tag) => tag.trim())
      .filter(Boolean)
    await patchEmoji(detailRow, { description: detailDraft.trim(), tags }, '描述与标签已更新')
  }

  const remove = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await learningApi.deleteEmoji(tenant, deleteTarget.hash)
      toast.success('表情已删除')
      setDeleteTarget(null)
      setDetailHash(null)
      if (items.length === 1 && offset > 0) setOffset(Math.max(0, offset - PAGE_SIZE))
      else await load()
    } catch (deleteError) {
      toast.error(getApiErrorMessage(deleteError, '删除表情失败'))
    } finally {
      setDeleting(false)
    }
  }

  const batchDelete = async () => {
    if (!selected.length) return
    setBatchDeleting(true)
    try {
      const result = await learningApi.batchDeleteEmoji(tenant, selected)
      toast.success(`已删除 ${result.deleted} 个表情`)
      setSelected([])
      setBatchConfirm(false)
      await load()
    } catch (batchError) {
      toast.error(getApiErrorMessage(batchError, '批量删除表情失败'))
    } finally {
      setBatchDeleting(false)
    }
  }

  const allSelected = items.length > 0 && items.every((row) => selected.includes(row.hash))

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {STATUS_FILTERS.map((filter) => (
          <button
            key={filter.key || 'all'}
            type="button"
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors',
              status === filter.key
                ? 'border-primary bg-primary/10 font-semibold text-primary'
                : 'border-transparent text-muted-foreground hover:bg-muted',
            )}
            onClick={() => {
              setStatus(filter.key)
              setOffset(0)
            }}
          >
            <span className={cn('h-1.5 w-1.5 rounded-full', statusDotClass(filter.key))} />
            {filter.label}
            <span className="tabular-nums text-muted-foreground">{counts[filter.countKey] ?? 0}</span>
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <Label className="text-xs">格式</Label>
          <Select
            value={format || 'all'}
            onValueChange={(value) => {
              setFormat(value === 'all' ? '' : value)
              setOffset(0)
            }}
          >
            <SelectTrigger className="w-28">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {FORMATS.map((item) => (
                <SelectItem key={item || 'all'} value={item || 'all'}>
                  {item ? item.toUpperCase() : '全部'}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label className="text-xs">排序</Label>
          <Select
            value={sortKey}
            onValueChange={(value) => {
              setSortKey(value)
              setOffset(0)
            }}
          >
            <SelectTrigger className="w-32">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {SORT_OPTIONS.map((item) => (
                <SelectItem key={item.key} value={item.key}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="min-w-[200px] flex-1 space-y-1">
          <Label className="text-xs">搜索</Label>
          <div className="flex gap-2">
            <Input
              value={searchDraft}
              placeholder="描述或标签"
              onChange={(event) => setSearchDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') submitSearch()
              }}
            />
            <Button variant="outline" onClick={submitSearch}>
              <Search className="h-4 w-4" />
              搜索
            </Button>
          </div>
        </div>
        <Button variant="outline" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          刷新
        </Button>
        <Button onClick={openUpload}>
          <Upload className="h-4 w-4" />
          上传表情
        </Button>
      </div>

      {selected.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border bg-muted/40 px-3 py-2">
          <span className="text-xs text-muted-foreground">已选择 {selected.length} 个表情</span>
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              setSelected(allSelected ? [] : Array.from(new Set([...selected, ...items.map((row) => row.hash)])))
            }
          >
            {allSelected ? '取消全选' : '全选本页'}
          </Button>
          <Button variant="outline" size="sm" onClick={() => setSelected([])}>
            取消选择
          </Button>
          <Button variant="destructive" size="sm" onClick={() => setBatchConfirm(true)}>
            <Trash2 className="h-4 w-4" />
            批量删除
          </Button>
        </div>
      )}

      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
      {loading && items.length === 0 ? (
        <LoadingBlock label="正在加载表情…" rows={4} />
      ) : items.length === 0 ? (
        <EmptyBlock
          title="暂无表情"
          description={search || status || format ? '没有匹配的表情，试试调整筛选条件。' : '聊天中收集到的表情会出现在这里。'}
          action={
            <Button variant="outline" onClick={openUpload}>
              <ImagePlus className="h-4 w-4" />
              上传第一个表情
            </Button>
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6">
            {items.map((row) => (
              <article key={row.hash} className="group min-w-0">
                <div className="relative overflow-hidden rounded-lg border bg-muted/30">
                  <button
                    type="button"
                    className="block aspect-square w-full"
                    onClick={() => setDetailHash(row.hash)}
                    title={row.description || row.hash}
                  >
                    <img
                      src={learningApi.emojiThumbnailUrl(tenant, row.hash)}
                      alt={row.description || '表情'}
                      loading="lazy"
                      className="h-full w-full object-contain p-1.5"
                    />
                  </button>
                  <span className="pointer-events-none absolute left-1.5 top-1.5 rounded bg-black/55 px-1 text-2xs uppercase text-white">
                    {row.format || 'img'}
                  </span>
                  <span
                    className={cn('absolute right-1.5 top-2 h-2 w-2 rounded-full', statusDotClass(row.status))}
                    title={STATUS_LABEL[row.status] ?? row.status}
                  />
                  <span className="absolute bottom-1.5 right-1.5 rounded bg-black/55 px-1 text-2xs tabular-nums text-white">
                    ×{row.count}
                  </span>
                  <div className="absolute left-1.5 top-1.5 translate-y-5">
                    <Checkbox
                      checked={selected.includes(row.hash)}
                      aria-label="选择该表情"
                      className="border-white/80 bg-white/80"
                      onCheckedChange={() => toggleSelection(row.hash)}
                    />
                  </div>
                </div>
                <p className="mt-1 line-clamp-2 min-h-[2.25rem] break-all text-xs leading-[1.125rem] text-muted-foreground">
                  {row.description || '暂无描述'}
                </p>
                <div className="mt-0.5 flex items-center justify-between">
                  <Button variant="ghost" size="sm" className="h-7 px-1.5 text-xs" onClick={() => setDetailHash(row.hash)}>
                    <Eye className="h-3.5 w-3.5" />
                    详情
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-7 px-1.5 text-xs text-destructive hover:text-destructive"
                    onClick={() => setDeleteTarget(row)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    删除
                  </Button>
                </div>
              </article>
            ))}
          </div>
          <Pager offset={offset} total={total} pageSize={PAGE_SIZE} onChange={setOffset} disabled={loading} />
        </>
      )}

      <Dialog
        open={Boolean(detailRow)}
        onOpenChange={(next) => {
          if (!next) setDetailHash(null)
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>表情包详情</DialogTitle>
            <DialogDescription>{detailRow ? STATUS_LABEL[detailRow.status] ?? detailRow.status : ''}</DialogDescription>
          </DialogHeader>
          {detailRow && (
            <div className="grid gap-4 sm:grid-cols-[220px_minmax(0,1fr)]">
              <div className="flex items-start justify-center rounded-lg border bg-muted/30 p-2">
                <img
                  src={learningApi.emojiImageUrl(tenant, detailRow.hash)}
                  alt={detailRow.description || '表情原图'}
                  className="max-h-[260px] w-full object-contain"
                />
              </div>
              <div className="min-w-0 space-y-2 text-sm">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant={detailRow.status === 'registered' ? 'default' : 'secondary'}>
                    {STATUS_LABEL[detailRow.status] ?? detailRow.status}
                  </Badge>
                  <Badge variant="outline">{(detailRow.format || 'img').toUpperCase()}</Badge>
                  <Badge variant="outline">发送 {detailRow.count} 次</Badge>
                </div>
                <div className="grid gap-1 text-xs text-muted-foreground">
                  <span>加入：{formatTime(detailRow.created_at)}</span>
                  <span>注册：{formatTime(detailRow.register_time)}</span>
                  <span>最后使用：{formatTime(detailRow.last_used)}</span>
                </div>
                <div className="break-all rounded bg-muted/50 px-2 py-1 font-mono text-2xs text-muted-foreground">
                  {detailRow.hash}
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="emoji-description">描述</Label>
                  <Textarea
                    id="emoji-description"
                    rows={3}
                    value={detailDraft}
                    placeholder="用于匹配回复内容"
                    onChange={(event) => setDetailDraft(event.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="emoji-tags">标签</Label>
                  <Input
                    id="emoji-tags"
                    value={detailTags}
                    placeholder="用逗号分隔，例如：猫, 开心"
                    onChange={(event) => setDetailTags(event.target.value)}
                  />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <Button variant="outline" size="sm" onClick={() => void saveDescription()} disabled={busy}>
                    保存编辑
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      void patchEmoji(
                        detailRow,
                        { enabled: !detailRow.enabled },
                        detailRow.enabled ? '表情已禁用' : '表情已启用',
                      )
                    }
                  >
                    {detailRow.enabled ? '禁用' : '启用'}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      void patchEmoji(
                        detailRow,
                        { registered: !detailRow.registered },
                        detailRow.registered ? '已取消注册' : '表情已注册',
                      )
                    }
                  >
                    {detailRow.registered ? '取消注册' : '注册'}
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    disabled={busy}
                    onClick={() => {
                      setDeleteTarget(detailRow)
                      setDetailHash(null)
                    }}
                  >
                    <Trash2 className="h-4 w-4" />
                    删除
                  </Button>
                </div>
                {detailRow.tags.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {detailRow.tags.map((tag) => (
                      <Badge key={tag} variant="secondary">
                        {tag}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog
        open={uploadOpen}
        onOpenChange={(next) => {
          if (!uploading) setUploadOpen(next)
        }}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>上传表情</DialogTitle>
            <DialogDescription>支持 PNG/JPG/GIF/WEBP/BMP，最大 5 MB；描述留空时由视觉模型生成。</DialogDescription>
          </DialogHeader>
          {uploadError && (
            <Alert variant="destructive">
              <AlertDescription>{uploadError}</AlertDescription>
            </Alert>
          )}
          <input ref={fileInputRef} type="file" accept="image/*" className="hidden" onChange={(event) => void pickFile(event)} />
          <div className="flex items-center gap-3 rounded-lg border border-dashed p-3">
            <div className="flex h-20 w-20 shrink-0 items-center justify-center overflow-hidden rounded bg-muted/40">
              {uploadPreview ? (
                <img src={uploadPreview} alt="待上传表情" className="h-full w-full object-contain" />
              ) : (
                <ImagePlus className="h-7 w-7 text-muted-foreground" />
              )}
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm">{uploadFile?.name ?? '未选择文件'}</p>
              {uploadFile && <p className="text-xs text-muted-foreground">{formatBytes(uploadFile.size)}</p>}
              <Button
                variant="outline"
                size="sm"
                className="mt-2"
                onClick={() => fileInputRef.current?.click()}
                disabled={uploading}
              >
                选择图片
              </Button>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="emoji-upload-description">描述（可选）</Label>
            <Input
              id="emoji-upload-description"
              value={uploadDescription}
              placeholder="留空由视觉模型生成"
              onChange={(event) => setUploadDescription(event.target.value)}
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setUploadOpen(false)} disabled={uploading}>
              取消
            </Button>
            <Button onClick={() => void submitUpload()} disabled={!uploadFile || uploading}>
              {uploading ? '上传中…' : '上传'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null)
        }}
        title="删除表情"
        description={`确认删除表情「${deleteTarget?.description || deleteTarget?.hash || ''}」？文件与索引会一起移除。`}
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void remove()}
      />

      <ConfirmDialog
        open={batchConfirm}
        onOpenChange={setBatchConfirm}
        title="批量删除表情"
        description={`确认删除选中的 ${selected.length} 个表情？文件与索引会一起移除。`}
        confirmLabel="全部删除"
        destructive
        loading={batchDeleting}
        onConfirm={() => void batchDelete()}
      />
    </div>
  )
}
