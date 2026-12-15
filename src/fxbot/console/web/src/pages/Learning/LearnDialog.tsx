import { useEffect, useState } from 'react'
import { Loader2, Sparkles } from 'lucide-react'
import { toast } from 'sonner'

import { EmptyBlock } from '@/components/memory/feedback'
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
import {
  learningApi,
  type ChatExpressionCandidate,
} from '@/lib/api/memory'

interface CandidateRow extends ChatExpressionCandidate {
  selected: boolean
}

interface LearnDialogProps {
  open: boolean
  tenant: string
  onOpenChange: (open: boolean) => void
  onImported: () => void
}

/** 从文本学习表达：prepare 分段 → extract 逐段提取 → 人工确认后 import。 */
export function LearnDialog({ open, tenant, onOpenChange, onImported }: LearnDialogProps) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [total, setTotal] = useState(0)
  const [done, setDone] = useState(0)
  const [candidates, setCandidates] = useState<CandidateRow[]>([])
  const [failedChunks, setFailedChunks] = useState<string[]>([])
  const [importing, setImporting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setText('')
    setBusy(false)
    setTotal(0)
    setDone(0)
    setCandidates([])
    setFailedChunks([])
    setImporting(false)
    setError(null)
  }, [open])

  const selectedCount = candidates.filter((item) => item.selected).length

  const extractChunks = async (chunks: string[]) => {
    setTotal(chunks.length)
    setDone(0)
    const seen = new Set(candidates.map((item) => `${item.situation}\n${item.style}`))
    const collected: CandidateRow[] = []
    const failed: string[] = []
    for (let index = 0; index < chunks.length; index += 1) {
      try {
        const result = await learningApi.extractExpressionLearning(tenant, chunks[index])
        for (const candidate of result.candidates ?? []) {
          const key = `${candidate.situation}\n${candidate.style}`
          if (seen.has(key)) continue
          seen.add(key)
          collected.push({ ...candidate, selected: true })
        }
      } catch {
        failed.push(chunks[index])
      } finally {
        setDone(index + 1)
      }
    }
    if (collected.length) setCandidates((prev) => [...prev, ...collected])
    if (failed.length) setFailedChunks((prev) => [...prev, ...failed])
    return { collected: collected.length, failed: failed.length }
  }

  const runLearning = async () => {
    const source = text.trim()
    if (!source) {
      setError('请先粘贴要学习的文本')
      return
    }
    setBusy(true)
    setError(null)
    setCandidates([])
    setFailedChunks([])
    try {
      const prepared = await learningApi.prepareExpressionLearning(source)
      const result = await extractChunks(prepared.chunks ?? [])
      if (result.collected) toast.success(`已提取 ${result.collected} 条候选`)
      else if (!result.failed) toast.warning('没有提取到可用表达')
      if (result.failed) toast.warning(`${result.failed} 段提取失败，可重试失败段`)
    } catch (learnError) {
      setError(getApiErrorMessage(learnError, '文本学习失败'))
    } finally {
      setBusy(false)
    }
  }

  const retryFailed = async () => {
    if (!failedChunks.length || busy) return
    const chunks = [...failedChunks]
    setFailedChunks([])
    setBusy(true)
    setError(null)
    try {
      const result = await extractChunks(chunks)
      if (!result.failed) toast.success('失败段已重新提取')
    } catch (retryError) {
      setError(getApiErrorMessage(retryError, '重试失败段失败'))
    } finally {
      setBusy(false)
    }
  }

  const updateCandidate = (index: number, patch: Partial<CandidateRow>) => {
    setCandidates((prev) => prev.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)))
  }

  const importSelected = async () => {
    const selected = candidates.filter((item) => item.selected)
    if (!selected.length) {
      setError('请选择要导入的候选')
      return
    }
    const items = selected.map((item) => ({
      situation: item.situation.trim(),
      style: item.style.trim(),
    }))
    if (items.some((item) => !item.situation || !item.style)) {
      setError('候选的情境和说法都不能为空')
      return
    }
    setImporting(true)
    setError(null)
    try {
      const result = await learningApi.importExpressions(tenant, items)
      toast.success(`已导入 ${result.imported} 条表达`)
      onOpenChange(false)
      onImported()
    } catch (importError) {
      setError(getApiErrorMessage(importError, '导入表达失败'))
    } finally {
      setImporting(false)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!busy && !importing) onOpenChange(next)
      }}
    >
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>从文本学习表达</DialogTitle>
          <DialogDescription>
            粘贴聊天记录或文本，模型按情境和说法提取候选；确认后才会写入该会话。
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="learn-text">学习文本</Label>
            <span className="text-2xs text-muted-foreground">{text.length} 字</span>
          </div>
          <Textarea
            id="learn-text"
            rows={8}
            value={text}
            maxLength={200000}
            placeholder="粘贴聊天记录或文本，模型会按情境和说法提取候选，确认后才写入"
            onChange={(event) => setText(event.target.value)}
            disabled={busy}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-muted-foreground">
            {busy ? `正在提取 ${done}/${total} 段…` : candidates.length ? `已提取 ${candidates.length} 条候选` : '提取结果不会自动生效，请先检查并修改候选。'}
          </span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={busy || (!text && !candidates.length && !failedChunks.length)}
              onClick={() => {
                setText('')
                setCandidates([])
                setFailedChunks([])
                setTotal(0)
                setDone(0)
                setError(null)
              }}
            >
              清空
            </Button>
            <Button size="sm" onClick={() => void runLearning()} disabled={busy || !text.trim()}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              {busy ? '提取中…' : '提取候选'}
            </Button>
          </div>
        </div>

        {failedChunks.length > 0 && (
          <Alert variant="warning">
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>有 {failedChunks.length} 段提取失败。</span>
              <Button variant="outline" size="sm" disabled={busy} onClick={() => void retryFailed()}>
                重试失败段
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {candidates.length === 0 ? (
          <EmptyBlock
            title="尚无候选"
            description="提取成功的候选会显示在这里，可逐条修改情境、说法与勾选状态。"
          />
        ) : (
          <div className="space-y-2">
            {candidates.map((candidate, index) => (
              <div key={`${candidate.situation}-${candidate.style}-${index}`} className="rounded-lg border p-3">
                <div className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    className="mt-2 h-4 w-4 accent-primary"
                    checked={candidate.selected}
                    aria-label="选择该候选"
                    onChange={(event) => updateCandidate(index, { selected: event.target.checked })}
                  />
                  <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label className="text-xs">情境</Label>
                      <Input
                        value={candidate.situation}
                        maxLength={60}
                        onChange={(event) => updateCandidate(index, { situation: event.target.value })}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">说法</Label>
                      <Input
                        value={candidate.style}
                        maxLength={60}
                        onChange={(event) => updateCandidate(index, { style: event.target.value })}
                      />
                    </div>
                  </div>
                </div>
                {candidate.evidence && (
                  <p className="mt-2 pl-7 text-xs text-muted-foreground">原文依据：{candidate.evidence}</p>
                )}
              </div>
            ))}
          </div>
        )}

        <DialogFooter className="flex-wrap items-center gap-2">
          <span className="mr-auto text-xs text-muted-foreground">已选 {selectedCount} 条</span>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={busy || importing}>
            取消
          </Button>
          <Button onClick={() => void importSelected()} disabled={busy || importing || !selectedCount}>
            {importing ? '导入中…' : '导入选中'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
