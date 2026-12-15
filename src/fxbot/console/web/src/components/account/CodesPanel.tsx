import { useState } from 'react'
import { Copy, Loader2, RefreshCw, Ticket } from 'lucide-react'
import { toast } from 'sonner'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { getApiErrorMessage } from '@/lib/api/client'
import { membershipApi, type MembershipCode } from '@/lib/api/account'
import { cn } from '@/lib/utils'

import { formatDateTime, type DurationUnit } from './datetime'

interface CodesPanelProps {
  codes: MembershipCode[]
  loading: boolean
  error: string | null
  onRefresh: () => void | Promise<void>
}

async function copyText(value: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value)
      return true
    }
  } catch {
    // 回退到 execCommand
  }
  try {
    const textarea = document.createElement('textarea')
    textarea.value = value
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    textarea.style.left = '-9999px'
    document.body.appendChild(textarea)
    textarea.focus()
    textarea.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(textarea)
    return ok
  } catch {
    return false
  }
}

export function CodesPanel({ codes, loading, error, onRefresh }: CodesPanelProps) {
  const [length, setLength] = useState('30')
  const [unit, setUnit] = useState<DurationUnit>('天')
  const [maxUse, setMaxUse] = useState('1')
  const [expireDays, setExpireDays] = useState('7')
  const [generating, setGenerating] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [generatedCode, setGeneratedCode] = useState('')

  const generate = async () => {
    const duration = Number(length)
    const uses = Number(maxUse)
    const days = Number(expireDays)
    if (!Number.isFinite(duration) || duration <= 0) {
      setFormError('时长必须大于 0')
      return
    }
    if (!Number.isFinite(uses) || uses <= 0) {
      setFormError('最大使用次数必须大于 0')
      return
    }
    if (!Number.isFinite(days) || days < 0) {
      setFormError('有效天数不能为负数')
      return
    }
    setGenerating(true)
    setFormError(null)
    try {
      const result = await membershipApi.generateCode({
        length: Math.floor(duration),
        unit,
        max_use: Math.floor(uses),
        expire_days: Math.floor(days) > 0 ? Math.floor(days) : undefined,
      })
      setGeneratedCode(result.code)
      toast.success(`已生成续费码 ${result.code}`)
      await onRefresh()
    } catch (generateError) {
      setFormError(getApiErrorMessage(generateError, '生成续费码失败'))
    } finally {
      setGenerating(false)
    }
  }

  const copy = async (code: string) => {
    const ok = await copyText(code)
    if (ok) toast.success('续费码已复制')
    else toast.error('复制失败，请手动选择复制')
  }

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
        <div className="flex items-center gap-2">
          <Ticket className="h-4 w-4 text-primary" />
          <CardTitle className="text-base">续费码</CardTitle>
          <Badge variant="secondary" className="px-1.5 py-0 text-2xs">
            {codes.length}
          </Badge>
        </div>
        <Button variant="ghost" size="sm" onClick={() => void onRefresh()} disabled={loading}>
          <RefreshCw className={cn('h-3.5 w-3.5', loading && 'animate-spin')} />
          刷新
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-end gap-3 rounded-md border bg-muted/30 p-3">
          <div className="space-y-1">
            <Label htmlFor="code-length" className="text-xs">
              时长
            </Label>
            <Input
              id="code-length"
              type="number"
              min={1}
              value={length}
              className="h-9 w-24"
              onChange={(event) => setLength(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label className="text-xs">单位</Label>
            <Select value={unit} onValueChange={(next) => setUnit(next as DurationUnit)}>
              <SelectTrigger className="h-9 w-24">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="天">天</SelectItem>
                <SelectItem value="月">月</SelectItem>
                <SelectItem value="年">年</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="code-max-use" className="text-xs">
              可用次数
            </Label>
            <Input
              id="code-max-use"
              type="number"
              min={1}
              value={maxUse}
              className="h-9 w-24"
              onChange={(event) => setMaxUse(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="code-expire-days" className="text-xs">
              有效天数
            </Label>
            <Input
              id="code-expire-days"
              type="number"
              min={0}
              value={expireDays}
              className="h-9 w-24"
              onChange={(event) => setExpireDays(event.target.value)}
            />
          </div>
          <Button size="sm" className="h-9" onClick={() => void generate()} disabled={generating}>
            {generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Ticket className="h-4 w-4" />}
            {generating ? '生成中…' : '生成续费码'}
          </Button>
          <span className="text-xs text-muted-foreground">有效天数 0 表示不过期</span>
        </div>

        {formError && <p className="text-sm text-destructive">{formError}</p>}

        {generatedCode && (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm">
            <span className="text-muted-foreground">刚生成：</span>
            <code className="font-mono font-semibold tracking-wider">{generatedCode}</code>
            <Button variant="outline" size="sm" onClick={() => void copy(generatedCode)}>
              <Copy className="h-3.5 w-3.5" />
              复制
            </Button>
          </div>
        )}

        {error && <p className="text-sm text-destructive">{error}</p>}

        {codes.length === 0 ? (
          <p className="rounded-md border border-dashed py-8 text-center text-sm text-muted-foreground">
            {loading ? '正在加载续费码…' : '暂无可用续费码'}
          </p>
        ) : (
          <div className="grid max-h-[360px] gap-2 overflow-y-auto pr-1 sm:grid-cols-2 xl:grid-cols-3">
            {codes.map((code) => (
              <div
                key={code.code}
                className="flex min-w-0 flex-col gap-2 rounded-md border bg-background/70 p-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <code className="min-w-0 break-all font-mono text-sm font-semibold tracking-wider">
                    {code.code}
                  </code>
                  <Badge
                    variant="outline"
                    className="shrink-0 border-emerald-500/40 text-emerald-600 dark:text-emerald-300"
                  >
                    {code.status === 'active' ? '可用' : code.status}
                  </Badge>
                </div>
                <div className="text-xs text-muted-foreground">
                  {code.length}
                  {code.unit} · 已用 {code.used_count}/{code.max_use}
                </div>
                <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span>有效期至 {code.expire_at ? formatDateTime(code.expire_at) : '长期'}</span>
                  <Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => void copy(code.code)}>
                    <Copy className="h-3.5 w-3.5" />
                    复制
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
