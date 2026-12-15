import { useEffect, useState } from 'react'
import { CalendarClock, Loader2 } from 'lucide-react'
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
import { getApiErrorMessage } from '@/lib/api/client'
import { membershipApi, type MembershipGroup } from '@/lib/api/account'

import {
  addDuration,
  formatDateTime,
  parseApiDate,
  toApiUnit,
  type DurationUnit,
} from './datetime'

function UnitSelect({ value, onChange }: { value: DurationUnit; onChange: (value: DurationUnit) => void }) {
  return (
    <Select value={value} onValueChange={(next) => onChange(next as DurationUnit)}>
      <SelectTrigger className="w-24" aria-label="续费单位">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="天">天</SelectItem>
        <SelectItem value="月">月</SelectItem>
        <SelectItem value="年">年</SelectItem>
      </SelectContent>
    </Select>
  )
}

interface GroupExtendDialogProps {
  open: boolean
  group: MembershipGroup | null
  onOpenChange: (open: boolean) => void
  onSaved: () => void | Promise<void>
}

/** 指定群快速续费：POST /membership/groups/{group_id}/extend。 */
export function GroupExtendDialog({
  open,
  group,
  onOpenChange,
  onSaved,
}: GroupExtendDialogProps) {
  const [length, setLength] = useState('30')
  const [unit, setUnit] = useState<DurationUnit>('天')
  const [operator, setOperator] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setLength('30')
    setUnit('天')
    setOperator('')
    setSaving(false)
    setError(null)
  }, [open, group])

  const value = Number(length)
  const validValue = Number.isFinite(value) && value > 0 ? Math.floor(value) : 0
  const currentExpiry = parseApiDate(group?.expires_at ?? group?.expiry)
  const now = new Date()
  const previewBase = currentExpiry && currentExpiry > now ? currentExpiry : now
  const preview = validValue > 0 ? addDuration(previewBase, validValue, unit) : null

  const submit = async () => {
    if (!group) return
    if (validValue <= 0) {
      setError('续费时长必须大于 0')
      return
    }
    setSaving(true)
    setError(null)
    try {
      const result = await membershipApi.extendGroup(group.group_id, {
        duration_value: validValue,
        duration_unit: toApiUnit(unit),
        operator_user_id: operator.trim() || undefined,
      })
      toast.success(
        `已为 ${result.group_id} 续费，到期时间 ${formatDateTime(result.expires_at ?? '')}`,
      )
      onOpenChange(false)
      await onSaved()
    } catch (submitError) {
      setError(getApiErrorMessage(submitError, '续费失败'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!saving ? onOpenChange(next) : undefined)}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>快速续费 · {group?.group_id ?? ''}</DialogTitle>
          <DialogDescription>
            在现有到期时间（已过期则从当前时间）基础上增加时长。
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5 sm:col-span-2">
            <Label>续费时长</Label>
            <div className="flex gap-2">
              <Input
                type="number"
                min={1}
                value={length}
                onChange={(event) => setLength(event.target.value)}
                aria-label="续费时长"
              />
              <UnitSelect value={unit} onChange={setUnit} />
            </div>
          </div>
          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="group-extend-operator">操作人（可选）</Label>
            <Input
              id="group-extend-operator"
              value={operator}
              placeholder="记录到续费审计"
              onChange={(event) => setOperator(event.target.value)}
            />
          </div>
        </div>

        <div className="flex items-center gap-2 rounded-md border bg-muted/40 px-3 py-2 text-sm">
          <CalendarClock className="h-4 w-4 text-muted-foreground" />
          <span className="text-muted-foreground">续费后到期：</span>
          <span className="font-medium">
            {preview ? formatDateTime(preview.toISOString()) : '-'}
          </span>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            取消
          </Button>
          <Button onClick={() => void submit()} disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            {saving ? '续费中…' : '确认续费'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

interface ConsoleExtendDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onSaved: () => void | Promise<void>
}

/** 控制台按时长续费/新增：POST /membership/extend。 */
export function ConsoleExtendDialog({ open, onOpenChange, onSaved }: ConsoleExtendDialogProps) {
  const [groupId, setGroupId] = useState('')
  const [length, setLength] = useState('30')
  const [unit, setUnit] = useState<DurationUnit>('天')
  const [renewer, setRenewer] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setGroupId('')
    setLength('30')
    setUnit('天')
    setRenewer('')
    setSaving(false)
    setError(null)
  }, [open])

  const value = Number(length)
  const validValue = Number.isFinite(value) && value > 0 ? Math.floor(value) : 0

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
    if (validValue <= 0) {
      setError('续费时长必须大于 0')
      return
    }
    setSaving(true)
    setError(null)
    try {
      const result = await membershipApi.extend({
        group_id: target,
        length: validValue,
        unit,
        renewer: renewer.trim() || undefined,
      })
      toast.success(`已续费 ${result.group_id}，到期时间 ${formatDateTime(result.expiry)}`)
      onOpenChange(false)
      await onSaved()
    } catch (submitError) {
      setError(getApiErrorMessage(submitError, '续费失败'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!saving ? onOpenChange(next) : undefined)}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>按时长续费 / 新增</DialogTitle>
          <DialogDescription>
            群记录不存在时会新建；该接口只按时长增加，不修改备注与到期状态。
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="console-extend-group">群号</Label>
            <Input
              id="console-extend-group"
              value={groupId}
              placeholder="QQ 群号，纯数字"
              onChange={(event) => setGroupId(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label>续费时长</Label>
            <div className="flex gap-2">
              <Input
                type="number"
                min={1}
                value={length}
                onChange={(event) => setLength(event.target.value)}
                aria-label="续费时长"
              />
              <UnitSelect value={unit} onChange={setUnit} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="console-extend-renewer">续费人（可选）</Label>
            <Input
              id="console-extend-renewer"
              value={renewer}
              placeholder="记录到续费审计"
              onChange={(event) => setRenewer(event.target.value)}
            />
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            取消
          </Button>
          <Button onClick={() => void submit()} disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            {saving ? '续费中…' : '确认续费'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
