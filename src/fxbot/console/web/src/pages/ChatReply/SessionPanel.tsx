import { useEffect, useState } from 'react'
import { Loader2, RotateCcw, Save, Settings2 } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { formatPercent, formatTime } from '@/components/ai/format'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  aiChatApi,
  type ChatSessionDigest,
  type ChatSessionSaveResult,
  type ChatSessionSettings,
} from '@/lib/api/ai'

const GLOBAL = '__global__'

interface SessionPanelProps {
  tenant: string
  settings: ChatSessionSettings | null
  digest: ChatSessionDigest | null
  digestError?: string | null
  loading: boolean
  error: string | null
  onRetry: () => void
  onSaved: (result: ChatSessionSaveResult) => void
}

export function SessionPanel({
  tenant,
  settings,
  digest,
  digestError,
  loading,
  error,
  onRetry,
  onSaved,
}: SessionPanelProps) {
  const [persona, setPersona] = useState('')
  const [provider, setProvider] = useState('')
  const [talkOverride, setTalkOverride] = useState(false)
  const [talkValue, setTalkValue] = useState(50)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [confirmReset, setConfirmReset] = useState(false)

  useEffect(() => {
    if (!settings) {
      setPersona('')
      setProvider('')
      setTalkOverride(false)
      setTalkValue(50)
      return
    }
    setPersona(settings.persona.bound)
    setProvider(settings.provider.bound)
    setTalkOverride(settings.talk_value.bound !== null)
    setTalkValue(Math.round((settings.talk_value.bound ?? settings.talk_value.effective) * 100))
  }, [settings])

  const dirty = Boolean(
    settings &&
      (persona !== settings.persona.bound ||
        provider !== settings.provider.bound ||
        talkOverride !== (settings.talk_value.bound !== null) ||
        (talkOverride && talkValue !== Math.round((settings.talk_value.bound ?? 0) * 100))),
  )
  const hasOverrides = Boolean(
    settings &&
      (settings.persona.bound ||
        settings.provider.bound ||
        settings.talk_value.bound !== null),
  )

  const save = async (reset = false) => {
    if (!settings || saving) return
    setSaving(true)
    setSaveError(null)
    try {
      const result = await aiChatApi.saveSession({
        tenant,
        persona: reset ? null : persona || null,
        provider: reset ? null : provider || null,
        talk_value: reset ? null : talkOverride ? talkValue / 100 : null,
      })
      onSaved(result)
      toast.success(
        result.history_cleared
          ? reset
            ? '已恢复全局设置，并清空该会话短期历史'
            : '会话设置已保存，并清空该会话短期历史'
          : reset
            ? '已恢复全局设置'
            : '会话设置已保存',
      )
      setConfirmReset(false)
    } catch (saveFailure) {
      setSaveError(getApiErrorMessage(saveFailure, reset ? '恢复全局设置失败' : '保存会话设置失败'))
    } finally {
      setSaving(false)
    }
  }

  if (loading && !settings) return <LoadingBlock label="正在加载会话设置…" rows={4} />
  if (error && !settings) return <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />
  if (!settings) {
    return <EmptyBlock title="暂无会话设置" description="选择一个有消息记录的会话后再调整设置。" icon={<Settings2 className="h-8 w-8" />} />
  }

  const proactiveSwitch =
    settings.proactive.switch === null ? '未设置' : settings.proactive.switch ? '已开启' : '已关闭'
  const jargonTotal = digest ? Object.values(digest.jargon).reduce((sum, value) => sum + Number(value || 0), 0) : 0
  const turnTotal = digest
    ? Object.values(digest.turns).reduce((sum, value) => sum + Number(value || 0), 0)
    : 0
  const expressionCursor = digest?.cursors.expression
  const jargonCursor = digest?.cursors.jargon

  return (
    <div className="space-y-4">
      {error && <ErrorBlock message={error} onRetry={onRetry} retrying={loading} />}
      {saveError && (
        <Alert variant="destructive">
          <AlertDescription>{saveError}</AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="text-base">当前会话设置</CardTitle>
              <p className="mt-1 break-all text-xs text-muted-foreground">{tenant}</p>
            </div>
            {dirty && <Badge variant="secondary">有未保存修改</Badge>}
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex flex-wrap gap-2">
            <span className="rounded-lg border bg-muted/40 px-3 py-1.5 text-xs">
              人格 <strong className="ml-1">{settings.persona.effective || '—'}</strong>
            </span>
            <span className="rounded-lg border bg-muted/40 px-3 py-1.5 text-xs">
              模型 <strong className="ml-1">{settings.provider.effective || '未指定'}</strong>
            </span>
            <span className="rounded-lg border bg-muted/40 px-3 py-1.5 text-xs">
              回复频率 <strong className="ml-1">{formatPercent(settings.talk_value.effective)}</strong>
            </span>
            <span className="rounded-lg border bg-muted/40 px-3 py-1.5 text-xs">
              主动接话 <strong className="ml-1">{proactiveSwitch}</strong>
            </span>
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <Label>人格</Label>
                {persona && <Badge variant="secondary">仅本会话</Badge>}
              </div>
              <Select
                value={persona || GLOBAL}
                onValueChange={(value) => setPersona(value === GLOBAL ? '' : value)}
                disabled={saving}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={GLOBAL}>跟随全局</SelectItem>
                  {settings.persona.options.map((name) => (
                    <SelectItem key={name} value={name}>
                      {name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                {persona ? '切换人格会清空本会话短期历史。' : `当前生效：${settings.persona.effective || '—'}`}
              </p>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <Label>模型提供方</Label>
                {provider && <Badge variant="secondary">仅本会话</Badge>}
              </div>
              <Select
                value={provider || GLOBAL}
                onValueChange={(value) => setProvider(value === GLOBAL ? '' : value)}
                disabled={saving}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={GLOBAL}>跟随路由与默认</SelectItem>
                  {settings.provider.options.map((name) => (
                    <SelectItem key={name} value={name}>
                      {name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                {provider ? '本会话固定使用该 Provider。' : `当前生效：${settings.provider.effective || '未指定'}`}
              </p>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <Label>回复频率</Label>
                <div className="flex items-center gap-1.5 text-2xs text-muted-foreground">
                  <span>{talkOverride ? '本会话覆盖' : '跟随全局'}</span>
                  <Switch
                    checked={talkOverride}
                    onCheckedChange={setTalkOverride}
                    disabled={saving}
                    aria-label="覆盖回复频率"
                  />
                </div>
              </div>
              <input
                type="range"
                min={0}
                max={100}
                step={1}
                value={talkValue}
                disabled={!talkOverride || saving}
                onChange={(event) => setTalkValue(Number(event.target.value))}
                className="h-2 w-full cursor-pointer appearance-none rounded bg-muted accent-primary disabled:cursor-not-allowed disabled:opacity-50"
              />
              <p className="text-xs text-muted-foreground">
                {talkOverride
                  ? `本会话覆盖为 ${talkValue}%`
                  : `当前生效：${formatPercent(settings.talk_value.effective)}`}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
            <p className="text-xs text-muted-foreground">
              切换人格会清空短期历史，学习记录和长期记忆不受影响。
            </p>
            <div className="flex gap-2">
              <Button
                variant="outline"
                onClick={() => setConfirmReset(true)}
                disabled={saving || !hasOverrides}
              >
                <RotateCcw className="h-4 w-4" />
                恢复全局
              </Button>
              <Button onClick={() => void save(false)} disabled={saving || !dirty}>
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                {saving ? '保存中…' : '保存修改'}
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">会话概况</CardTitle>
        </CardHeader>
        <CardContent>
          {digestError ? (
            <Alert variant="destructive">
              <AlertDescription>{digestError}</AlertDescription>
            </Alert>
          ) : !digest ? (
            <p className="text-sm text-muted-foreground">暂无会话概况数据。</p>
          ) : (
            <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
              <div className="rounded-lg border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">最近活跃</div>
                <div className="mt-1 font-medium">{formatTime(digest.state.last_active_at)}</div>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">轮次</div>
                <div className="mt-1 font-medium">共 {turnTotal} 轮</div>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">学习资产</div>
                <div className="mt-1 font-medium">
                  黑话 {jargonTotal} · 表达 {digest.expressions.total}
                </div>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">群风格</div>
                <div className="mt-1 font-medium">
                  {digest.style
                    ? `v${digest.style.version} · 规则 ${digest.style.rules} · 示例 ${digest.style.examples}`
                    : '未学习'}
                </div>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">表情包</div>
                <div className="mt-1 font-medium">
                  启用 {digest.emoji.enabled} / 共 {digest.emoji.total}
                </div>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">学习游标</div>
                <div className="mt-1 text-xs font-medium">
                  表达落后 {expressionCursor?.backlog ?? '—'} 条 · 黑话落后 {jargonCursor?.backlog ?? '—'} 条
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirmReset}
        onOpenChange={setConfirmReset}
        title="恢复全局设置"
        description="将人格、Provider 与回复频率恢复为全局默认。若本会话指定过人格，会同时清空短期历史。"
        confirmLabel="恢复"
        destructive
        loading={saving}
        onConfirm={() => void save(true)}
      />
    </div>
  )
}
