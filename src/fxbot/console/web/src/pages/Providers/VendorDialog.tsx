import { useMemo, useState, type ReactNode } from 'react'
import { KeyRound, Loader2, Save } from 'lucide-react'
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
import {
  aiProviderApi,
  type VendorItem,
  type VendorPayload,
  type VendorTypeOption,
} from '@/lib/api/ai'

interface VendorFormState {
  name: string
  type: string
  base_url: string
  api_key: string
}

function emptyForm(vendorTypes: VendorTypeOption[]): VendorFormState {
  const option = vendorTypes.find((item) => item.type === 'openai') ?? vendorTypes[0]
  return {
    name: '',
    type: option?.type ?? '',
    base_url: option?.default_base_url ?? '',
    api_key: '',
  }
}

function formFromItem(item: VendorItem): VendorFormState {
  return {
    name: item.name,
    type: item.type,
    base_url: item.base_url,
    api_key: '',
  }
}

interface FieldProps {
  label: string
  hint?: ReactNode
  htmlFor?: string
  children: ReactNode
}

function Field({ label, hint, htmlFor, children }: FieldProps) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <div className="flex h-5 items-center justify-between gap-2">
        <Label htmlFor={htmlFor} className="leading-none">
          {label}
        </Label>
        {hint ? (
          <span className="truncate text-2xs text-muted-foreground">{hint}</span>
        ) : null}
      </div>
      {children}
    </div>
  )
}

interface VendorDialogProps {
  open: boolean
  editing: VendorItem | null
  vendorTypes: VendorTypeOption[]
  onOpenChange: (open: boolean) => void
  onSaved: () => Promise<void> | void
}

export function VendorDialog({
  open,
  editing,
  vendorTypes,
  onOpenChange,
  onSaved,
}: VendorDialogProps) {
  const [form, setForm] = useState<VendorFormState>(() =>
    editing ? formFromItem(editing) : emptyForm(vendorTypes),
  )
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const selectedType = useMemo(
    () => vendorTypes.find((item) => item.type === form.type),
    [vendorTypes, form.type],
  )

  const handleTypeChange = (type: string) => {
    const option = vendorTypes.find((item) => item.type === type)
    setForm((prev) => ({
      ...prev,
      type,
      base_url: option?.default_base_url || prev.base_url,
    }))
  }

  const submit = async () => {
    const name = form.name.trim()
    const baseUrl = form.base_url.trim()
    if (!name) {
      setError('请输入厂商名称')
      return
    }
    if (!form.type) {
      setError('请选择接口协议')
      return
    }
    if (!form.api_key.trim() && (!editing || !editing.has_api_key)) {
      setError(editing ? '该厂商还没有 API Key，请填写新密钥' : '新增厂商必须填写 API Key')
      return
    }
    if (!baseUrl) {
      setError('请输入 Base URL')
      return
    }
    if (!/^https?:\/\//i.test(baseUrl)) {
      setError('Base URL 需以 http:// 或 https:// 开头')
      return
    }

    const payload: VendorPayload = { type: form.type, base_url: baseUrl }
    if (!editing) payload.name = name
    if (form.api_key.trim()) payload.api_key = form.api_key.trim()

    setSaving(true)
    setError(null)
    try {
      if (editing) await aiProviderApi.updateVendor(editing.name, payload)
      else await aiProviderApi.createVendor(payload)
      toast.success(editing ? '厂商已保存' : '厂商已添加')
      onOpenChange(false)
      await onSaved()
    } catch (submitError) {
      setError(getApiErrorMessage(submitError, '保存厂商失败'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!saving ? onOpenChange(next) : undefined)}>
      <DialogContent
        className="max-h-[90vh] overflow-y-auto sm:max-w-lg"
        onOpenAutoFocus={(event) => event.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>{editing ? `编辑厂商 · ${editing.name}` : '添加厂商'}</DialogTitle>
          <DialogDescription>
            一个厂商保存接口协议、Base URL 与 API Key，下面可以挂多个模型。
            厂商名称支持中英文、数字、下划线、点和短横线，创建后不可修改。
          </DialogDescription>
        </DialogHeader>

        {vendorTypes.length === 0 && (
          <Alert variant="warning">
            <KeyRound className="h-4 w-4" />
            <AlertDescription>没有可用的接口类型，请先安装对应 SDK。</AlertDescription>
          </Alert>
        )}
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="厂商名称" htmlFor="vendor-name">
            <Input
              id="vendor-name"
              value={form.name}
              disabled={Boolean(editing)}
              placeholder="例如：DeepSeek"
              onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
            />
          </Field>
          <Field label="接口协议">
            <Select value={form.type || undefined} onValueChange={handleTypeChange}>
              <SelectTrigger>
                <SelectValue placeholder="请选择接口协议" />
              </SelectTrigger>
              <SelectContent>
                {vendorTypes.map((option) => (
                  <SelectItem key={option.type} value={option.type}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field
            label="API Key"
            htmlFor="vendor-api-key"
            hint={editing?.has_api_key ? '已配置 · 留空保留' : '未配置'}
          >
            <Input
              id="vendor-api-key"
              type="password"
              value={form.api_key}
              placeholder={editing ? '留空则保持原密钥不变' : 'sk-...'}
              autoComplete="new-password"
              autoCorrect="off"
              autoCapitalize="off"
              spellCheck={false}
              data-1p-ignore="true"
              data-lpignore="true"
              data-form-type="other"
              data-bwignore="true"
              className="bg-background"
              onChange={(event) => setForm((prev) => ({ ...prev, api_key: event.target.value }))}
            />
          </Field>
          <Field label="Base URL" htmlFor="vendor-base-url">
            <Input
              id="vendor-base-url"
              value={form.base_url}
              placeholder={selectedType?.default_base_url || 'https://api.example.com/v1'}
              onChange={(event) => setForm((prev) => ({ ...prev, base_url: event.target.value }))}
            />
          </Field>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            取消
          </Button>
          <Button onClick={() => void submit()} disabled={saving || vendorTypes.length === 0}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? '保存中…' : '保存'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
