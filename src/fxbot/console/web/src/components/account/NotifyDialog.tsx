import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, ImagePlus, Loader2, Send, X, XCircle } from 'lucide-react'
import { toast } from 'sonner'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import {
  membershipApi,
  type MembershipGroup,
  type MembershipNotifyResult,
} from '@/lib/api/account'

const MAX_IMAGES = 9
const MAX_IMAGE_BYTES = 8 * 1024 * 1024
const NOTIFY_TASK_KEY = 'fxbot_membership_notify_task'

function requestId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 15) | 64
  bytes[8] = (bytes[8]! & 63) | 128
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

interface NotifyImage {
  id: string
  name: string
  dataUrl: string
}

interface NotifyDialogProps {
  open: boolean
  targets: MembershipGroup[]
  onOpenChange: (open: boolean) => void
  onResult: (result: MembershipNotifyResult) => void
}

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(reader.error ?? new Error('读取图片失败'))
    reader.readAsDataURL(file)
  })
}

export function NotifyDialog({ open, targets, onOpenChange, onResult }: NotifyDialogProps) {
  const [text, setText] = useState('')
  const [images, setImages] = useState<NotifyImage[]>([])
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<MembershipNotifyResult | null>(null)
  const [taskId, setTaskId] = useState(() => localStorage.getItem(NOTIFY_TASK_KEY) || '')
  const [taskMissing, setTaskMissing] = useState(false)
  const onResultRef = useRef(onResult)
  onResultRef.current = onResult

  useEffect(() => {
    if (!open) return
    setText('')
    setImages([])
    setSending(false)
    setError(null)
    setResult(null)
  }, [open])

  useEffect(() => {
    if (!open || !taskId) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const state = await membershipApi.notifyTask(taskId)
        if (cancelled) return
        setResult(state)
        setTaskMissing(false)
        setSending(state.status === 'running')
        setError(null)
        if (state.status === 'completed') onResultRef.current(state)
        if (state.status === 'running') timer = setTimeout(() => void poll(), 1500)
      } catch (loadError) {
        if (cancelled) return
        setSending(false)
        setTaskMissing(loadError instanceof ApiError && loadError.status === 404)
        setError(`${getApiErrorMessage(loadError, '查询任务失败')}；任务结果尚未确认，请勿重新发送整批。`)
        timer = setTimeout(() => void poll(), 3000)
      }
    }
    void poll()
    return () => { cancelled = true; clearTimeout(timer) }
  }, [open, taskId])

  const handleFiles = async (fileList: FileList | null) => {
    const files = Array.from(fileList ?? [])
    if (files.length === 0) return
    setError(null)
    const remaining = MAX_IMAGES - images.length
    if (remaining <= 0) {
      setError(`通知图片最多 ${MAX_IMAGES} 张`)
      return
    }
    if (files.length > remaining) {
      setError(`通知图片最多 ${MAX_IMAGES} 张，已忽略超出部分`)
    }
    for (const [index, file] of files.slice(0, remaining).entries()) {
      if (!file.type.startsWith('image/')) {
        setError(`「${file.name}」不是图片文件`)
        continue
      }
      if (file.size > MAX_IMAGE_BYTES) {
        setError(`「${file.name}」超过 8MB 限制`)
        continue
      }
      try {
        const dataUrl = await readAsDataUrl(file)
        setImages((prev) =>
          prev.length >= MAX_IMAGES
            ? prev
            : [
                ...prev,
                {
                  id: `${Date.now()}-${index}-${file.name}`,
                  name: file.name,
                  dataUrl,
                },
              ],
        )
      } catch {
        setError(`读取「${file.name}」失败`)
      }
    }
  }

  const submit = async () => {
    if ((taskId && !taskMissing) || sending) return
    if (targets.length === 0) {
      setError('请先选择要通知的群组')
      return
    }
    if (!text.trim() && images.length === 0) {
      setError('通知内容和图片不能同时为空')
      return
    }
    setSending(true)
    setError(null)
    // 即使旧请求仍在网络中，复用同一 ID 也只可能登记一份任务。
    const id = taskId || requestId()
    localStorage.setItem(NOTIFY_TASK_KEY, id)
    try {
      const response = await membershipApi.notify({
        request_id: id,
        group_ids: targets.map((group) => group.group_id),
        text: text.trim(),
        images: images.length > 0 ? images.map((image) => image.dataUrl) : undefined,
      })
      setResult(response)
      setTaskMissing(false)
      setTaskId(id)
      if (response.status === 'completed') onResultRef.current(response)
      toast.info('通知任务已登记，可关闭窗口，稍后查看逐群结果')
    } catch (submitError) {
      if (submitError instanceof ApiError && submitError.status >= 400 && submitError.status < 500 && submitError.status !== 409) {
        localStorage.removeItem(NOTIFY_TASK_KEY)
        setTaskId('')
        setError(getApiErrorMessage(submitError, '通知参数被拒绝'))
      } else {
        setTaskId(id)
        setError('请求结果未知，正在按任务 ID 核对，请勿再次发送整批')
      }
    } finally {
      setSending(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>批量通知</DialogTitle>
          <DialogDescription>
            已选择 {targets.length} 个群。通知在后台按任务执行，断线后继续查询；结果未知的群不会自动重发。
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="max-h-24 overflow-y-auto rounded-md border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          目标群：
          {targets.length === 0
            ? '（未选择）'
            : targets.map((group) => group.group_id).join('、')}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="notify-text">消息文本</Label>
          <Textarea
            id="notify-text"
            rows={6}
            value={text}
            maxLength={4000}
            placeholder="输入要发送的消息内容；可只发图片"
            onChange={(event) => setText(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">{text.length} / 4000 字</p>
        </div>

        <div className="space-y-2">
          <Label>图片附件（可选，最多 {MAX_IMAGES} 张，单张 8MB）</Label>
          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-input bg-background px-3 py-2 text-sm hover:bg-accent">
              <ImagePlus className="h-4 w-4" />
              选择图片
              <input
                type="file"
                accept="image/*"
                multiple
                className="sr-only"
                onChange={(event) => {
                  const files = event.target.files
                  event.target.value = ''
                  void handleFiles(files)
                }}
              />
            </label>
            <span className="text-xs text-muted-foreground">已选 {images.length} 张</span>
          </div>
          {images.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {images.map((image) => (
                <div
                  key={image.id}
                  className="relative h-20 w-20 overflow-hidden rounded-md border"
                >
                  <img src={image.dataUrl} alt={image.name} className="h-full w-full object-cover" />
                  <button
                    type="button"
                    aria-label={`移除 ${image.name}`}
                    className="absolute right-0.5 top-0.5 rounded-full bg-background/90 p-0.5 text-foreground shadow"
                    onClick={() => setImages((prev) => prev.filter((item) => item.id !== image.id))}
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {result && (
          <Alert>
            <AlertTitle className="flex flex-wrap items-center gap-2">
              本次通知结果
              <Badge variant="outline" className="border-emerald-500/40 text-emerald-600 dark:text-emerald-300">
                成功 {result.sent}
              </Badge>
              <Badge variant="outline" className="border-destructive/40 text-destructive">
                失败 {result.failed}
              </Badge>
              {result.unknown > 0 && <Badge variant="outline">待核对 {result.unknown}</Badge>}
            </AlertTitle>
            <AlertDescription>
              <div className="mt-2 max-h-48 space-y-1 overflow-y-auto">
                {(result.items ?? []).map((item) => (
                  <div
                    key={item.group_id}
                    className="flex items-start gap-2 rounded border bg-background/60 px-2 py-1 text-xs"
                  >
                    {item.status === 'pending' || item.status === 'sending' ? (
                      <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin" />
                    ) : item.success ? (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                    ) : (
                      <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />
                    )}
                    <span className="font-mono">{item.group_id}</span>
                    <span className="text-muted-foreground">
                      {item.status === 'pending' ? '等待发送' : item.status === 'sending' ? '正在发送' : item.success ? '发送成功' : item.error || '发送失败'}
                    </span>
                  </div>
                ))}
                {(result.items ?? []).length === 0 && (
                  <p className="text-xs text-muted-foreground">后端未返回逐项结果。</p>
                )}
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                {result.status === 'running' ? '任务仍在发送，可关闭窗口后再查看。' : '任务已结束。结果未知的群需先核对是否送达，不能直接重发整批。'}
              </p>
            </AlertDescription>
          </Alert>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {result ? '关闭' : '取消'}
          </Button>
          {taskId && result?.status === 'completed' && <Button variant="outline" onClick={() => {
            localStorage.removeItem(NOTIFY_TASK_KEY)
            setTaskId(''); setTaskMissing(false); setResult(null); setError(null); setText(''); setImages([])
          }}>新建通知</Button>}
          <Button onClick={() => void submit()} disabled={(Boolean(taskId) && !taskMissing) || sending || targets.length === 0}>
            {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            {sending ? '登记或发送中…' : taskId && taskMissing ? '使用原任务 ID 登记' : taskId ? '任务已登记' : '发送通知'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
