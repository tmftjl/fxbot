import { useEffect, useState } from 'react'
import { BookOpen, Loader2, Trash2, Upload } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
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
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorMessage } from '@/lib/api/client'
import { aiPersonaApi } from '@/lib/api/ai'

const MAX_TEXT_CHARS = 100_000
const MAX_SOURCE_CHARS = 200

interface KnowledgeDialogProps {
  open: boolean
  persona: string | null
  onOpenChange: (open: boolean) => void
  onCountChange: (persona: string, count: number) => void
}

export function KnowledgeDialog({ open, persona, onOpenChange, onCountChange }: KnowledgeDialogProps) {
  const [count, setCount] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [source, setSource] = useState('webui_import')
  const [busy, setBusy] = useState<'import' | 'clear' | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [confirmClear, setConfirmClear] = useState(false)

  const loadStats = async () => {
    if (!persona) return
    setLoading(true)
    setError(null)
    try {
      const stats = await aiPersonaApi.getKnowledgeStats(persona)
      setCount(stats.count)
      onCountChange(persona, stats.count)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载知识库统计失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (open && persona) {
      setText('')
      setSource('webui_import')
      setSuccess(null)
      setError(null)
      setCount(null)
      void loadStats()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, persona])

  const importText = async () => {
    if (!persona) return
    const value = text.trim()
    if (!value) {
      setError('请输入要导入的知识文本')
      return
    }
    if (value.length > MAX_TEXT_CHARS) {
      setError(`知识文本不能超过 ${MAX_TEXT_CHARS.toLocaleString('zh-CN')} 字符`)
      return
    }
    if (source.trim().length > MAX_SOURCE_CHARS) {
      setError(`知识来源不能超过 ${MAX_SOURCE_CHARS} 字符`)
      return
    }
    setBusy('import')
    setError(null)
    setSuccess(null)
    try {
      const usedSource = source.trim() || 'webui_import'
      const result = await aiPersonaApi.importKnowledgeText(persona, value, usedSource)
      setCount(result.count)
      onCountChange(persona, result.count)
      setText('')
      setSuccess(`${result.message || `知识已导入，当前共 ${result.count} 条`}（来源：${usedSource}）`)
      toast.success(result.message || '知识已导入')
    } catch (importError) {
      setError(getApiErrorMessage(importError, '导入知识失败'))
    } finally {
      setBusy(null)
    }
  }

  const clear = async () => {
    if (!persona) return
    setBusy('clear')
    setError(null)
    setSuccess(null)
    try {
      const result = await aiPersonaApi.clearKnowledge(persona)
      setCount(0)
      onCountChange(persona, 0)
      setSuccess(result.message || '知识库已清空')
      toast.success(result.message || '知识库已清空')
      setConfirmClear(false)
    } catch (clearError) {
      setError(getApiErrorMessage(clearError, '清空知识库失败'))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Dialog open={open} onOpenChange={(next) => (!busy ? onOpenChange(next) : undefined)}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>知识库管理 · {persona ?? ''}</DialogTitle>
            <DialogDescription>
              知识片段按人格隔离存储，会参与该人格的真实对话检索；清空不会删除人格或聊天记忆。
            </DialogDescription>
          </DialogHeader>

          {loading ? (
            <LoadingBlock label="正在读取知识库统计…" rows={2} />
          ) : error && count === null ? (
            <ErrorBlock message={error} onRetry={() => void loadStats()} retrying={loading} />
          ) : (
            <>
              <div className="flex items-baseline gap-2 rounded-lg border bg-muted/40 px-4 py-3">
                <span className="text-2xl font-bold text-primary">{count ?? 0}</span>
                <span className="text-sm text-muted-foreground">条知识片段</span>
                <BookOpen className="ml-auto h-5 w-5 text-muted-foreground" />
              </div>

              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              {success && (
                <Alert>
                  <AlertDescription>{success}</AlertDescription>
                </Alert>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="knowledge-source">来源标记</Label>
                <Input
                  id="knowledge-source"
                  value={source}
                  maxLength={MAX_SOURCE_CHARS}
                  placeholder="webui_import"
                  onChange={(event) => setSource(event.target.value)}
                />
                <p className="text-xs text-muted-foreground">用于区分文本来源，留空按 webui_import 保存。</p>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor="knowledge-text">导入文本</Label>
                  <span className="text-2xs text-muted-foreground">
                    {text.length.toLocaleString('zh-CN')} / {MAX_TEXT_CHARS.toLocaleString('zh-CN')}
                  </span>
                </div>
                <Textarea
                  id="knowledge-text"
                  rows={9}
                  value={text}
                  placeholder="输入要导入的知识文本…"
                  onChange={(event) => setText(event.target.value)}
                />
              </div>

              <DialogFooter className="gap-2 sm:justify-between">
                <Button
                  variant="outline"
                  className="text-destructive"
                  onClick={() => setConfirmClear(true)}
                  disabled={Boolean(busy) || (count ?? 0) === 0}
                >
                  <Trash2 className="h-4 w-4" />
                  清空知识库
                </Button>
                <div className="flex gap-2">
                  <Button variant="outline" onClick={() => onOpenChange(false)} disabled={Boolean(busy)}>
                    关闭
                  </Button>
                  <Button onClick={() => void importText()} disabled={Boolean(busy)}>
                    {busy === 'import' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                    {busy === 'import' ? '导入中…' : '导入文本'}
                  </Button>
                </div>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={confirmClear}
        onOpenChange={setConfirmClear}
        title="清空知识库"
        description={`确认清空「${persona ?? ''}」的全部知识片段？人格本身和聊天记忆不会被删除。`}
        confirmLabel="清空"
        destructive
        loading={busy === 'clear'}
        onConfirm={() => void clear()}
      />
    </>
  )
}
