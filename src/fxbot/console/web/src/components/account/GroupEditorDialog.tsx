import { useEffect, useMemo, useState } from 'react'
import { Loader2, Save } from 'lucide-react'
import { toast } from 'sonner'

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
  membershipApi,
  type AccountBot,
  type MembershipGroup,
} from '@/lib/api/account'

import {
  addDuration,
  formatDateTime,
  toLocalInput,
  type DurationUnit,
} from './datetime'

interface GroupEditorDialogProps {
  open: boolean
  mode: 'create' | 'edit'
  group: MembershipGroup | null
  bots: AccountBot[]
  onOpenChange: (open: boolean) => void
  onSaved: () => void | Promise<void>
}

function defaultExpiryInput(): string {
  return toLocalInput(new Date(Date.now() + 30 * 86_400_000))
}

export function GroupEditorDialog({
  open,
  mode,
  group,
  bots,
  onOpenChange,
  onSaved,
}: GroupEditorDialogProps) {
  const [groupId, setGroupId] = useState('')
  const [expiresInput, setExpiresInput] = useState(defaultExpiryInput)
  const [length, setLength] = useState('0')
  const [unit, setUnit] = useState<DurationUnit>('天')
  const [managedByBot, setManagedByBot] = useState('')
  const [remark, setRemark] = useState('')
  const [status, setStatus] = useState('active')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setError(null)
    setSaving(false)
    if (mode === 'edit' && group) {
      setGroupId(group.group_id)
      setExpiresInput(toLocalInput(group.expires_at ?? group.expiry))
      setLength('0')
      setUnit('天')
      setManagedByBot(group.managed_by_bot ?? '')
      setRemark(group.remark ?? '')
      setStatus(group.status === 'expired' ? 'expired' : 'active')
    } else {
      setGroupId('')
      setExpiresInput(defaultExpiryInput())
      setLength('0')
      setUnit('天')
      setManagedByBot('')
      setRemark('')
      setStatus('active')
    }
  }, [open, mode, group])

  const numericLength = Number(length)
  const validLength = Number.isFinite(numericLength) && numericLength >= 0 ? numericLength : 0

  const computedExpiry = useMemo(() => {
    const parsed = expiresInput ? new Date(expiresInput) : null
    if (parsed && !Number.isNaN(parsed.getTime()) && validLength > 0) {
      return addDuration(parsed, validLength, unit)
    }
    if (validLength > 0) return addDuration(new Date(), validLength, unit)
    return parsed && !Number.isNaN(parsed.getTime()) ? parsed : null
  }, [expiresInput, validLength, unit])

  const submit = async () => {
    const target = groupId.trim()
    if (!target) {
      setError('请输入群号')
      return
    }
    if (!/^\d+$/.test(target)) {
      setError('群号应为纯数字')
      return
    }
    if (!computedExpiry) {
      setError('请选择到期时间，或填写大于 0 的续费时长')
      return
    }
    if (Number.isNaN(computedExpiry.getTime())) {
      setError('到期时间格式不正确')
      return
    }
    setSaving(true)
    setError(null)
    try {
      await membershipApi.upsert(target, {
        expires_at: computedExpiry.toISOString(),
        status,
        managed_by_bot: managedByBot.trim() || null,
        remark: remark.trim() || null,
      })
      toast.success(mode === 'create' ? `已新增会员群 ${target}` : `已保存会员群 ${target}`)
      onOpenChange(false)
      await onSaved()
    } catch (submitError) {
      setError(getApiErrorMessage(submitError, '保存会员群失败'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!saving ? onOpenChange(next) : undefined)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{mode === 'create' ? '新增会员群' : `编辑会员群 · ${group?.group_id ?? ''}`}</DialogTitle>
          <DialogDescription>
            保存后立即失效会员缓存；到期时间按本地时区填写，提交时转换为 UTC。
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="membership-group-id">群号</Label>
            <Input
              id="membership-group-id"
              value={groupId}
              disabled={mode === 'edit'}
              placeholder="QQ 群号，纯数字"
              onChange={(event) => setGroupId(event.target.value)}
            />
            {mode === 'edit' && (
              <p className="text-xs text-muted-foreground">群号是会员记录主键，编辑时不可修改。</p>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="membership-expiry">到期时间</Label>
            <Input
              id="membership-expiry"
              type="datetime-local"
              value={expiresInput}
              onChange={(event) => setExpiresInput(event.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label>快捷延长（可选）</Label>
            <div className="flex gap-2">
              <Input
                type="number"
                min={0}
                max={9999}
                value={length}
                onChange={(event) => setLength(event.target.value)}
                aria-label="续费时长"
              />
              <Select value={unit} onValueChange={(value) => setUnit(value as DurationUnit)}>
                <SelectTrigger className="w-24">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="天">天</SelectItem>
                  <SelectItem value="月">月</SelectItem>
                  <SelectItem value="年">年</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <p className="text-xs text-muted-foreground">
              以所选到期时间（或当前时间）为基准增加时长。
            </p>
          </div>

          <div className="sm:col-span-2 rounded-md border bg-muted/40 px-3 py-2 text-sm">
            <span className="text-muted-foreground">保存后的到期时间：</span>
            <span className="font-medium">
              {computedExpiry ? formatDateTime(computedExpiry.toISOString()) : '未设置'}
            </span>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="membership-managed-bot">管理 Bot</Label>
            <Input
              id="membership-managed-bot"
              list="membership-bot-options"
              value={managedByBot}
              placeholder="platform:bot_id，可手动填写"
              onChange={(event) => setManagedByBot(event.target.value)}
            />
            <datalist id="membership-bot-options">
              {bots.map((bot) => (
                <option key={bot.key} value={bot.key}>
                  {bot.label}
                </option>
              ))}
            </datalist>
            <p className="text-xs text-muted-foreground">
              用于裸群号找回平台与 Bot；在线 Bot 可作为候选项。
            </p>
          </div>

          <div className="space-y-1.5">
            <Label>记录状态</Label>
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="active">有效</SelectItem>
                <SelectItem value="expired">已过期</SelectItem>
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">
              状态与到期时间独立保存；到期时间早于今天时页面仍显示已过期。
            </p>
          </div>

          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="membership-remark">备注</Label>
            <Textarea
              id="membership-remark"
              rows={3}
              value={remark}
              maxLength={500}
              placeholder="可选，例如续费联系人、套餐说明"
              onChange={(event) => setRemark(event.target.value)}
            />
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            取消
          </Button>
          <Button onClick={() => void submit()} disabled={saving}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? '保存中…' : '保存'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
