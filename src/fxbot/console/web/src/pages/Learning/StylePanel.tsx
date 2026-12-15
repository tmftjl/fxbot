import { useEffect, useState } from 'react'
import { RefreshCw, Save, Trash2 } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/memory/confirm-dialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatTime } from '@/components/memory/format'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorMessage } from '@/lib/api/client'
import { learningApi, type ChatStyle } from '@/lib/api/memory'
import { cn } from '@/lib/utils'

export function StylePanel({ tenant }: { tenant: string }) {
  const [style, setStyle] = useState<ChatStyle | null>(null)
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await learningApi.getStyle(tenant)
      setStyle(result.style)
      setDraft(result.style?.manual_override ?? '')
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载群风格失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant])

  const save = async () => {
    if (draft.trim().length > 200) {
      setError('人工覆盖不能超过 200 字')
      return
    }
    setSaving(true)
    setError(null)
    try {
      const result = await learningApi.saveStyle(tenant, draft.trim())
      setStyle(result.style)
      setDraft(result.style.manual_override)
      toast.success(draft.trim() ? '群风格覆盖已保存' : '已取消人工覆盖')
    } catch (saveError) {
      setError(getApiErrorMessage(saveError, '保存群风格失败'))
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    setDeleting(true)
    setError(null)
    try {
      await learningApi.deleteStyle(tenant)
      setStyle(null)
      setDraft('')
      setConfirmDelete(false)
      toast.success('群风格已删除')
    } catch (deleteError) {
      setError(getApiErrorMessage(deleteError, '删除群风格失败'))
    } finally {
      setDeleting(false)
    }
  }

  if (loading) return <LoadingBlock label="正在加载群风格…" rows={3} />
  if (error && !style) return <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />

  return (
    <div className="space-y-4">
      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle className="text-base">群风格</CardTitle>
          <Button variant="ghost" size="sm" onClick={() => void load()} disabled={loading || saving}>
            <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
            刷新
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {style ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Badge variant="secondary">v{style.version}</Badge>
                <Badge variant="secondary">规则 {style.rules.length}</Badge>
                <Badge variant="secondary">示例 {style.examples.length}</Badge>
                <Badge variant="secondary">学习 {style.learn_count}</Badge>
                <Badge variant="secondary">使用 {style.use_count}</Badge>
                <Badge variant="outline">证据 {style.evidence_count}</Badge>
                <span className="text-muted-foreground">最近使用：{formatTime(style.last_used_at)}</span>
                <span className="text-muted-foreground">更新：{formatTime(style.updated_at)}</span>
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">风格摘要</div>
                <p className="whitespace-pre-wrap break-words text-sm">{style.summary || '—'}</p>
              </div>
              {style.rules.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">规则</div>
                  <div className="flex flex-wrap gap-1.5">
                    {style.rules.map((rule, index) => (
                      <Badge key={`${rule}-${index}`} variant="outline">
                        {rule}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
              {style.examples.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">示例原话</div>
                  <ul className="space-y-1 text-sm">
                    {style.examples.map((example, index) => (
                      <li key={`${example.seq ?? index}-${example.text}`} className="rounded border bg-muted/30 px-2 py-1">
                        <span className="break-words">{example.text}</span>
                        {example.seq !== undefined && (
                          <span className="ml-2 text-xs text-muted-foreground">#{example.seq}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : (
            <EmptyBlock
              title="尚未学习到群风格"
              description="开启配置中的「学习群风格与黑话」并产生对话后自动生成；也可以直接填写人工覆盖。"
            />
          )}

          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="style-override">人工覆盖</Label>
              <span className="text-2xs text-muted-foreground">{draft.length} / 200</span>
            </div>
            <Textarea
              id="style-override"
              rows={4}
              maxLength={200}
              value={draft}
              placeholder="留空表示取消人工覆盖；最多 200 字。"
              onChange={(event) => setDraft(event.target.value)}
              disabled={saving || deleting}
            />
            <p className="text-xs text-muted-foreground">人工覆盖会优先于自动学习的摘要与规则参与回复生成。</p>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2 border-t pt-3">
            <Button
              variant="outline"
              className="text-destructive"
              onClick={() => setConfirmDelete(true)}
              disabled={!style || saving || deleting}
            >
              <Trash2 className="h-4 w-4" />
              删除风格
            </Button>
            <Button onClick={() => void save()} disabled={saving || deleting || (!style && !draft.trim())}>
              <Save className="h-4 w-4" />
              {saving ? '保存中…' : '保存覆盖'}
            </Button>
          </div>

          {!style && draft.trim() && (
            <Alert>
              <AlertDescription>保存后会创建一条人工覆盖风格记录。</AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="删除群风格"
        description={`确认删除会话「${tenant}」的群风格？删除后立即停止注入，下次学习会重新生成。`}
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void remove()}
      />
    </div>
  )
}
