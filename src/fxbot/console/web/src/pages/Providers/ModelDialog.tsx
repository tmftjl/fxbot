import { useMemo, useState, type ReactNode } from 'react'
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
import { getApiErrorMessage } from '@/lib/api/client'
import {
  aiProviderApi,
  type ModelPayload,
  type ProviderItem,
  type ProviderTypeOption,
  type VendorItem,
} from '@/lib/api/ai'

const CAPABILITY_LABELS: Record<string, string> = {
  chat: '对话',
  embedding: '嵌入',
  stt: '语音识别',
  tts: '语音合成',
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

interface ModelFormState {
  name: string
  vendor: string
  provider_type: string
  model: string
  timeout: string
  embedding_dim: string
  embed_batch_limit: string
  voice: string
}

function capabilityOptions(types: ProviderTypeOption[], vendorType: string) {
  const seen = new Set<string>()
  const result: Array<{ value: string; label: string }> = []
  for (const item of types) {
    if (item.type !== vendorType || seen.has(item.provider_type)) continue
    seen.add(item.provider_type)
    result.push({
      value: item.provider_type,
      label: CAPABILITY_LABELS[item.provider_type] ?? item.provider_type,
    })
  }
  return result
}

function defaultsFor(
  types: ProviderTypeOption[],
  vendorType: string,
  capability: string,
  current: ModelFormState,
): ModelFormState {
  const option = types.find(
    (item) => item.type === vendorType && item.provider_type === capability,
  )
  if (!option) return { ...current, provider_type: capability }
  return {
    ...current,
    provider_type: capability,
    timeout: String(option.default_timeout ?? current.timeout ?? 60),
    embedding_dim:
      capability === 'embedding'
        ? String(option.default_embedding_dim ?? 1536)
        : '',
    embed_batch_limit:
      capability === 'embedding'
        ? String(option.default_embed_batch_limit ?? 25)
        : '',
    voice: capability === 'tts' ? option.default_voice ?? 'alloy' : '',
  }
}

function initialForm(
  vendors: VendorItem[],
  types: ProviderTypeOption[],
  defaultVendor?: string,
): ModelFormState {
  const vendor =
    vendors.find((item) => item.name === defaultVendor) ?? vendors[0] ?? null
  const vendorType = vendor?.type ?? ''
  const options = capabilityOptions(types, vendorType)
  const capability =
    options.find((item) => item.value === 'chat')?.value ?? options[0]?.value ?? 'chat'
  return defaultsFor(types, vendorType, capability, {
    name: '',
    vendor: vendor?.name ?? '',
    provider_type: capability,
    model: '',
    timeout: '60',
    embedding_dim: '',
    embed_batch_limit: '',
    voice: '',
  })
}

function formFromItem(item: ProviderItem): ModelFormState {
  return {
    name: item.name,
    vendor: item.vendor,
    provider_type: item.provider_type,
    model: item.model,
    timeout: String(item.timeout ?? 60),
    embedding_dim:
      item.embedding_dim === null || item.embedding_dim === undefined
        ? ''
        : String(item.embedding_dim),
    embed_batch_limit:
      item.embed_batch_limit === null || item.embed_batch_limit === undefined
        ? ''
        : String(item.embed_batch_limit),
    voice: item.voice ?? '',
  }
}

interface ModelDialogProps {
  open: boolean
  editing: ProviderItem | null
  vendors: VendorItem[]
  types: ProviderTypeOption[]
  defaultVendor?: string
  onOpenChange: (open: boolean) => void
  onSaved: () => Promise<void> | void
}

export function ModelDialog({
  open,
  editing,
  vendors,
  types,
  defaultVendor,
  onOpenChange,
  onSaved,
}: ModelDialogProps) {
  const [form, setForm] = useState<ModelFormState>(() =>
    editing ? formFromItem(editing) : initialForm(vendors, types, defaultVendor),
  )
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const currentVendor = useMemo(
    () => vendors.find((item) => item.name === form.vendor) ?? null,
    [vendors, form.vendor],
  )
  const vendorType = currentVendor?.type ?? ''
  const capabilities = useMemo(
    () => capabilityOptions(types, vendorType),
    [types, vendorType],
  )

  const handleVendorChange = (name: string) => {
    const vendor = vendors.find((item) => item.name === name)
    setForm((prev) => {
      const options = capabilityOptions(types, vendor?.type ?? '')
      const capability =
        options.find((item) => item.value === prev.provider_type)?.value ??
        options.find((item) => item.value === 'chat')?.value ??
        options[0]?.value ??
        'chat'
      return defaultsFor(types, vendor?.type ?? '', capability, {
        ...prev,
        vendor: name,
      })
    })
  }

  const handleCapabilityChange = (capability: string) => {
    setForm((prev) => defaultsFor(types, vendorType, capability, prev))
  }

  const submit = async () => {
    const name = form.name.trim()
    const model = form.model.trim()
    const timeout = Number(form.timeout)
    if (!form.vendor) {
      setError('请先选择厂商；还没有厂商时请先在左侧添加厂商')
      return
    }
    if (!name) {
      setError('请输入模型名称')
      return
    }
    if (!form.provider_type) {
      setError('请选择模型能力')
      return
    }
    if (!model) {
      setError('请输入模型标识符')
      return
    }
    if (!Number.isFinite(timeout) || timeout <= 0 || timeout > 600) {
      setError('超时时间需在 0-600 秒之间')
      return
    }
    if (form.provider_type === 'embedding') {
      const dim = Number(form.embedding_dim)
      const limit = Number(form.embed_batch_limit)
      if (!Number.isInteger(dim) || dim < 1 || dim > 65536) {
        setError('向量维度需在 1-65536 之间')
        return
      }
      if (!Number.isInteger(limit) || limit < 1 || limit > 2048) {
        setError('单次批量上限需在 1-2048 之间')
        return
      }
    }

    const payload: ModelPayload = {
      vendor: form.vendor,
      provider_type: form.provider_type,
      model,
      timeout,
    }
    if (!editing) payload.name = name
    if (form.provider_type === 'embedding') {
      payload.embedding_dim = Number(form.embedding_dim)
      payload.embed_batch_limit = Number(form.embed_batch_limit)
    }
    if (form.provider_type === 'tts') payload.voice = form.voice.trim()

    setSaving(true)
    setError(null)
    try {
      if (editing) await aiProviderApi.updateModel(editing.name, payload)
      else await aiProviderApi.createModel(payload)
      toast.success(editing ? '模型已保存' : '模型已添加')
      onOpenChange(false)
      await onSaved()
    } catch (submitError) {
      setError(getApiErrorMessage(submitError, '保存模型失败'))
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
          <DialogTitle>{editing ? `编辑模型 · ${editing.name}` : '添加模型'}</DialogTitle>
          <DialogDescription>
            模型归属于厂商；API Key 与 Base URL 由厂商配置统一提供。
            模型名称在路由、默认模型、会话绑定中使用，创建后不可修改。
          </DialogDescription>
        </DialogHeader>

        {vendors.length === 0 && (
          <Alert variant="warning">
            <AlertDescription>还没有模型厂商，请先在左侧添加厂商。</AlertDescription>
          </Alert>
        )}
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="模型名称" htmlFor="model-name">
            <Input
              id="model-name"
              value={form.name}
              disabled={Boolean(editing)}
              placeholder="例如：DeepSeek-chat"
              onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
            />
          </Field>
          <Field label="所属厂商">
            <Select value={form.vendor || undefined} onValueChange={handleVendorChange}>
              <SelectTrigger>
                <SelectValue placeholder="请选择厂商" />
              </SelectTrigger>
              <SelectContent>
                {vendors.map((vendor) => (
                  <SelectItem key={vendor.name} value={vendor.name}>
                    {vendor.name} · {vendor.type_label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="能力">
            <Select value={form.provider_type || undefined} onValueChange={handleCapabilityChange}>
              <SelectTrigger>
                <SelectValue placeholder="请选择能力" />
              </SelectTrigger>
              <SelectContent>
                {capabilities.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="模型标识符" htmlFor="model-identifier">
            <Input
              id="model-identifier"
              value={form.model}
              placeholder="例如：deepseek-chat"
              onChange={(event) => setForm((prev) => ({ ...prev, model: event.target.value }))}
            />
          </Field>
          <Field label="超时时间（秒）" htmlFor="model-timeout">
            <Input
              id="model-timeout"
              type="number"
              min={0}
              max={600}
              value={form.timeout}
              onChange={(event) => setForm((prev) => ({ ...prev, timeout: event.target.value }))}
            />
          </Field>
          {currentVendor && (
            <Field label="厂商信息">
              <div className="flex h-9 min-w-0 items-center rounded-md border border-border/60 bg-muted/30 px-3 text-xs text-muted-foreground">
                <span className="truncate" title={currentVendor.base_url}>
                  {currentVendor.base_url}
                </span>
                <span className="ml-auto shrink-0 pl-2">
                  {currentVendor.has_api_key ? '密钥已配置' : '密钥未配置'}
                </span>
              </div>
            </Field>
          )}
          {form.provider_type === 'embedding' && (
            <>
              <Field label="向量维度" htmlFor="model-dim">
                <Input
                  id="model-dim"
                  type="number"
                  min={1}
                  max={65536}
                  value={form.embedding_dim}
                  onChange={(event) =>
                    setForm((prev) => ({ ...prev, embedding_dim: event.target.value }))
                  }
                />
              </Field>
              <Field label="单次批量上限" htmlFor="model-batch">
                <Input
                  id="model-batch"
                  type="number"
                  min={1}
                  max={2048}
                  value={form.embed_batch_limit}
                  onChange={(event) =>
                    setForm((prev) => ({ ...prev, embed_batch_limit: event.target.value }))
                  }
                />
              </Field>
            </>
          )}
          {form.provider_type === 'tts' && (
            <Field label="音色" htmlFor="model-voice">
              <Input
                id="model-voice"
                value={form.voice}
                placeholder="alloy"
                onChange={(event) => setForm((prev) => ({ ...prev, voice: event.target.value }))}
              />
            </Field>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            取消
          </Button>
          <Button onClick={() => void submit()} disabled={saving || vendors.length === 0}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? '保存中…' : '保存'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
