import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, ImagePlus, RefreshCw, Trash2, Upload } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatBytes, formatEpoch, readFileBase64 } from '@/components/memory/format'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  amemorixApi,
  type AmemorixImage,
  type AmemorixImageDetail,
  type AmemorixImageStatus,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 24

const SOURCE_LABELS: Record<string, string> = {
  chat: '聊天消息',
  manual: '手动写入',
  user_statement: '消息原话',
  model_description: '模型识别',
}

const CONFIRM_LABELS: Record<string, string> = {
  unconfirmed: '待核对',
  confirmed: '已确认',
}

export function ImagesPanel({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<AmemorixImage[]>([])
  const [status, setStatus] = useState<AmemorixImageStatus | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retrying, setRetrying] = useState(false)

  const [description, setDescription] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [detailRow, setDetailRow] = useState<AmemorixImage | null>(null)
  const [detail, setDetail] = useState<AmemorixImageDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState<AmemorixImage | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    setStatusError(null)
    try {
      const [result, statusResult] = await Promise.all([
        amemorixApi.images(tenant, PAGE_SIZE, offset),
        amemorixApi.imageStatus().catch((statusFailure) => {
          setStatusError(getApiErrorMessage(statusFailure, '图片状态不可用'))
          return null
        }),
      ])
      setItems(result.items)
      if (result.error) setError(result.error)
      if (statusResult) setStatus(statusResult)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载图片记忆失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, offset])

  const uploadImage = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!file.type.startsWith('image/')) {
      setUploadError('只能上传图片文件')
      return
    }
    setUploading(true)
    setUploadError(null)
    try {
      const contentBase64 = await readFileBase64(file)
      await amemorixApi.uploadImage(tenant, contentBase64, description.trim())
      setDescription('')
      toast.success('图片记忆已写入')
      if (offset !== 0) setOffset(0)
      else await load()
    } catch (uploadFailure) {
      setUploadError(getApiErrorMessage(uploadFailure, '写入图片记忆失败'))
    } finally {
      setUploading(false)
    }
  }

  const retryImages = async () => {
    setRetrying(true)
    try {
      const result = await amemorixApi.retryImages()
      toast.success(`已重试 ${result.count ?? 0} 个任务`)
      await load()
    } catch (retryError) {
      toast.error(getApiErrorMessage(retryError, '重试失败任务失败'))
    } finally {
      setRetrying(false)
    }
  }

  const openDetail = async (row: AmemorixImage) => {
    setDetailRow(row)
    setDetail(null)
    setDetailLoading(true)
    try {
      setDetail(await amemorixApi.imageDetail(tenant, row.asset_id))
    } catch (detailError) {
      toast.error(getApiErrorMessage(detailError, '加载图片详情失败'))
      setDetailRow(null)
    } finally {
      setDetailLoading(false)
    }
  }

  const removeImage = async () => {
    if (!deleteTarget) return
    if (!deleteTarget.occurrence_id) {
      toast.warning('当前会话没有这张图片的出现记录')
      return
    }
    setDeleting(true)
    try {
      await amemorixApi.deleteImage(tenant, deleteTarget.occurrence_id)
      toast.success('图片记忆已删除')
      setDeleteTarget(null)
      setDetailRow(null)
      setDetail(null)
      if (items.length === 1 && offset > 0) setOffset(Math.max(0, offset - PAGE_SIZE))
      else await load()
    } catch (deleteError) {
      toast.error(getApiErrorMessage(deleteError, '删除图片记忆失败'))
    } finally {
      setDeleting(false)
    }
  }

  const detailOccurrence = detail?.occurrences.find((item) => item.occurrence_id === detailRow?.occurrence_id)
    ?? detail?.occurrences[0]
    ?? null

  const stats = status?.stats ?? {}

  return (
    <div className="space-y-3">
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle className="text-base">图片记忆</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Input
              value={description}
              placeholder="图片描述（可选）"
              className="w-48"
              onChange={(event) => setDescription(event.target.value)}
            />
            <Button variant="outline" onClick={() => fileInputRef.current?.click()} disabled={uploading}>
              <Upload className="h-4 w-4" />
              {uploading ? '上传中…' : '上传图片'}
            </Button>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(event) => void uploadImage(event)}
            />
            <Button variant="outline" onClick={() => void retryImages()} disabled={retrying}>
              <RefreshCw className={cn('h-4 w-4', retrying && 'animate-spin')} />
              重试失败任务
            </Button>
            <Button variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
              刷新
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
            <span>已记住 <strong className="text-foreground">{stats.asset_count ?? 0}</strong> 张</span>
            <span>图片说明 <strong className="text-foreground">{stats.observation_count ?? 0}</strong></span>
            <span>关联记忆 <strong className="text-foreground">{stats.link_count ?? 0}</strong></span>
            <Badge variant={status?.status === 'ready' ? 'default' : 'secondary'}>
              {status?.status ?? '未知状态'}
            </Badge>
            {status?.dimension !== undefined && <span>维度 {status.dimension}</span>}
            {status?.message && <span className="text-amber-600 dark:text-amber-400">{status.message}</span>}
          </div>
          {statusError && <p className="text-xs text-amber-600 dark:text-amber-400">{statusError}</p>}
          {uploadError && (
            <Alert variant="destructive">
              <AlertDescription>{uploadError}</AlertDescription>
            </Alert>
          )}
          {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}

          {loading && items.length === 0 ? (
            <LoadingBlock label="正在加载图片记忆…" rows={3} />
          ) : items.length === 0 ? (
            <EmptyBlock
              title="当前会话没有图片记忆"
              description={offset > 0 ? '这一页没有更多图片了。' : '聊天中的图片会按会话写入长期记忆，也可以手动上传。'}
              action={
                <Button variant="outline" onClick={() => fileInputRef.current?.click()} disabled={uploading}>
                  <ImagePlus className="h-4 w-4" />
                  上传图片
                </Button>
              }
            />
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-6">
              {items.map((row) => (
                <article key={`${row.asset_id}:${row.occurrence_id}`} className="min-w-0">
                  <button
                    type="button"
                    className="relative block aspect-square w-full overflow-hidden rounded-lg border bg-muted/30 hover:border-primary"
                    onClick={() => void openDetail(row)}
                  >
                    {row.occurrence_id ? (
                      <img
                        src={amemorixApi.imageUrl(tenant, row.occurrence_id)}
                        alt="图片记忆"
                        loading="lazy"
                        className="h-full w-full object-contain"
                      />
                    ) : (
                      <span className="flex h-full w-full items-center justify-center text-xs text-muted-foreground">
                        无当前会话出现记录
                      </span>
                    )}
                    {row.occurrence_count > 1 && (
                      <span className="absolute bottom-1.5 right-1.5 rounded bg-black/55 px-1 text-2xs tabular-nums text-white">
                        ×{row.occurrence_count}
                      </span>
                    )}
                  </button>
                  <div className="mt-1 flex items-center justify-between text-2xs text-muted-foreground">
                    <span className="truncate">
                      {row.width} × {row.height}
                    </span>
                    <span className="shrink-0">{formatBytes(row.byte_size)}</span>
                  </div>
                  <div className="mt-0.5 flex items-center justify-between">
                    <Button variant="ghost" size="sm" className="h-7 px-1.5 text-xs" onClick={() => void openDetail(row)}>
                      详情
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 px-1.5 text-xs text-destructive hover:text-destructive"
                      disabled={!row.occurrence_id}
                      onClick={() => setDeleteTarget(row)}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      删除
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          )}

          {(offset > 0 || items.length >= PAGE_SIZE) && (
            <div className="flex items-center justify-between gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={offset === 0 || loading}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                <ChevronLeft className="h-4 w-4" />
                上一页
              </Button>
              <span className="text-xs text-muted-foreground">第 {Math.floor(offset / PAGE_SIZE) + 1} 页</span>
              <Button
                variant="outline"
                size="sm"
                disabled={items.length < PAGE_SIZE || loading}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                下一页
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog
        open={Boolean(detailRow)}
        onOpenChange={(next) => {
          if (!next) {
            setDetailRow(null)
            setDetail(null)
          }
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>图片记忆</DialogTitle>
            <DialogDescription>
              {detailOccurrence ? `${detailOccurrence.chat_name || detailOccurrence.chat_id} · ${formatEpoch(detailOccurrence.occurred_at || detailOccurrence.created_at)}` : ''}
            </DialogDescription>
          </DialogHeader>
          {detailLoading ? (
            <LoadingBlock label="正在加载图片详情…" rows={3} />
          ) : (
            <div className="grid gap-4 sm:grid-cols-[260px_minmax(0,1fr)]">
              <div className="space-y-2">
                <div className="flex min-h-[180px] items-center justify-center overflow-hidden rounded-lg border bg-muted/30 p-2">
                  {detailOccurrence ? (
                    <img
                      src={amemorixApi.imageUrl(tenant, detailOccurrence.occurrence_id)}
                      alt="图片原图"
                      className="max-h-[300px] w-full object-contain"
                    />
                  ) : (
                    <span className="text-xs text-muted-foreground">没有可预览的图片</span>
                  )}
                </div>
                {detail && (
                  <div className="space-y-1 text-xs text-muted-foreground">
                    <div className="break-all font-mono">{detail.asset.content_hash}</div>
                    <div>
                      {detail.asset.mime_type} · {formatBytes(detail.asset.byte_size)} · {detail.asset.width}×
                      {detail.asset.height}
                    </div>
                    <div>状态：{detail.asset.status}</div>
                  </div>
                )}
              </div>

              <div className="min-w-0 space-y-4 text-sm">
                {detail && detail.occurrences.length > 0 && (
                  <section>
                    <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                      出现记录（{detail.occurrences.length}）
                    </div>
                    <div className="space-y-1.5">
                      {detail.occurrences.map((occurrence) => (
                        <div key={occurrence.occurrence_id} className="rounded-md border bg-muted/30 px-2 py-1.5">
                          <div className="flex flex-wrap items-center gap-1.5 text-xs">
                            <Badge variant="outline">{SOURCE_LABELS[occurrence.source_kind] ?? occurrence.source_kind}</Badge>
                            <span>{occurrence.chat_name || occurrence.chat_id}</span>
                            <span className="text-muted-foreground">
                              {formatEpoch(occurrence.occurred_at || occurrence.created_at)}
                            </span>
                          </div>
                          {occurrence.message_id && (
                            <div className="mt-1 break-all font-mono text-2xs text-muted-foreground">
                              消息 {occurrence.message_id}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </section>
                )}

                <section>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                    记忆中的说明（{detail?.observations.length ?? 0}）
                  </div>
                  {detail?.observations.length ? (
                    <div className="space-y-2">
                      {detail.observations.map((observation) => (
                        <div key={observation.observation_id} className="border-l-2 pl-2.5">
                          <p className="whitespace-pre-wrap break-words text-sm">{observation.text}</p>
                          <div className="mt-1 flex flex-wrap gap-1.5">
                            <Badge variant="outline">
                              {SOURCE_LABELS[observation.source_kind] ?? observation.source_kind}
                            </Badge>
                            {CONFIRM_LABELS[observation.confirm_status] && (
                              <Badge variant="secondary">{CONFIRM_LABELS[observation.confirm_status]}</Badge>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">还没有记录说明。</p>
                  )}
                </section>

                <section>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                    关联记忆（{detail?.links.filter((link) => link.memory).length ?? 0}）
                  </div>
                  {detail?.links.filter((link) => link.memory).length ? (
                    <div className="space-y-1.5">
                      {detail.links
                        .filter((link) => link.memory)
                        .map((link) => (
                          <div key={link.link_id} className="flex items-start gap-2 text-xs">
                            <Badge variant="outline">{link.target_type}</Badge>
                            <span className="break-words">{link.memory?.content}</span>
                          </div>
                        ))}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">暂无关联记忆。</p>
                  )}
                </section>
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setDetailRow(null)}>
              关闭
            </Button>
            <Button
              variant="destructive"
              disabled={!detailRow?.occurrence_id || deleting}
              onClick={() => {
                if (detailRow) {
                  setDeleteTarget(detailRow)
                  setDetailRow(null)
                  setDetail(null)
                }
              }}
            >
              <Trash2 className="h-4 w-4" />
              删除这张图片
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null)
        }}
        title="删除图片记忆"
        description="确认删除这张图片在当前会话的出现记录？文件与关联由服务端按当前出现记录处理。"
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void removeImage()}
      />
    </div>
  )
}
