import { useEffect, useState } from 'react'
import { Loader2, Plus, Save, Trash2 } from 'lucide-react'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { getApiErrorMessage } from '@/lib/api/client'
import { aiConfigApi, isMaskedSecret } from '@/lib/api/ai'

const WEB_ADAPTERS = [
  { value: 'deepseek', label: 'DeepSeek', baseUrl: 'https://api.deepseek.com' },
  { value: 'tavily', label: 'Tavily', baseUrl: 'https://api.tavily.com' },
  { value: 'anysearch', label: 'AnySearch', baseUrl: 'https://api.anysearch.com' },
  { value: 'exa', label: 'Exa', baseUrl: 'https://api.exa.ai' },
  { value: 'firecrawl', label: 'Firecrawl', baseUrl: 'https://api.firecrawl.dev' },
]

interface WebServiceEntry {
  name: string
  adapter: string
  base_url: string
  api_key: string
  timeout: number
  search_depth: string
  extract_depth: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function asNumber(value: unknown, fallback: number): number {
  const number = Number(value)
  return Number.isFinite(number) ? number : fallback
}

interface WebServiceDialogProps {
  open: boolean
  serviceName: string | null
  onOpenChange: (open: boolean) => void
  onSaved: () => Promise<void> | void
}

export function WebServiceDialog({ open, serviceName, onOpenChange, onSaved }: WebServiceDialogProps) {
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [systemConfig, setSystemConfig] = useState<Record<string, unknown>>({})
  const [revisions, setRevisions] = useState<Record<string, string>>({})
  const [existingKey, setExistingKey] = useState('')
  const [hasExistingKey, setHasExistingKey] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [form, setForm] = useState({
    name: '',
    adapter: 'deepseek',
    api_key: '',
    base_url: '',
    timeout: '60',
    search_depth: 'basic',
    extract_depth: 'basic',
    preview_chars: '4000',
  })

  const load = async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const data = await aiConfigApi.getConfig()
      const system = data.configs.system ?? {}
      const chat = isRecord(system.chat) ? system.chat : {}
      const web = isRecord(chat.web) ? chat.web : {}
      const services = Array.isArray(web.services) ? web.services.filter(isRecord) : []
      const entry = services.find((item) => asString(item.name) === serviceName)
      if (entry) {
        const key = asString(entry.api_key)
        const masked = isMaskedSecret(key)
        setExistingKey(key)
        setHasExistingKey(Boolean(key.trim()))
        setForm({
          name: serviceName ?? '',
          adapter: asString(entry.adapter) || 'deepseek',
          api_key: '',
          base_url: asString(entry.base_url),
          timeout: String(asNumber(entry.timeout, 60)),
          search_depth: asString(entry.search_depth) || 'basic',
          extract_depth: asString(entry.extract_depth) || 'basic',
          preview_chars: String(asNumber(web.preview_chars, 4000)),
        })
        if (masked && !hasExistingKey) setHasExistingKey(true)
      } else {
        setExistingKey('')
        setHasExistingKey(false)
        setForm({
          name: '',
          adapter: 'deepseek',
          api_key: '',
          base_url: '',
          timeout: '60',
          search_depth: 'basic',
          extract_depth: 'basic',
          preview_chars: String(asNumber(web.preview_chars, 4000)),
        })
      }
      setSystemConfig(system)
      setRevisions(data.revisions)
    } catch (loadFailure) {
      setLoadError(getApiErrorMessage(loadFailure, '加载联网服务配置失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (open) void load()
    // 只在打开时读取一次；serviceName 由父级在打开前确定。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, serviceName])

  const persist = async (serviceList: Array<Record<string, unknown>>, previewChars: number) => {
    const nextSystem = JSON.parse(JSON.stringify(systemConfig)) as Record<string, unknown>
    if (!isRecord(nextSystem.chat)) nextSystem.chat = {}
    const chat = nextSystem.chat as Record<string, unknown>
    if (!isRecord(chat.web)) chat.web = {}
    const web = chat.web as Record<string, unknown>
    web.services = serviceList
    web.preview_chars = previewChars
    const nextRevisions = await aiConfigApi.saveSystemConfig(nextSystem, revisions)
    setSystemConfig(nextSystem)
    setRevisions({ ...revisions, ...nextRevisions })
  }

  const save = async () => {
    const name = form.name.trim()
    const apiKey = form.api_key.trim()
    if (!name) {
      setError('请填写服务名称')
      return
    }
    if (!serviceName && !apiKey) {
      setError('请填写 API Key')
      return
    }
    if (serviceName && serviceName !== name && !apiKey) {
      setError('修改服务名称时请重新输入 API Key')
      return
    }
    if (serviceName && !hasExistingKey && !apiKey) {
      setError('请填写 API Key')
      return
    }
    const timeout = Number(form.timeout)
    if (!Number.isFinite(timeout) || timeout < 1 || timeout > 300) {
      setError('超时时间应大于 0 且不超过 300 秒')
      return
    }
    const previewChars = Number(form.preview_chars)
    if (!Number.isInteger(previewChars) || previewChars < 500 || previewChars > 12000) {
      setError('内容预览字数需在 500-12000 之间')
      return
    }
    if (form.base_url.trim()) {
      try {
        const url = new URL(form.base_url.trim())
        if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
          throw new Error('invalid')
        }
      } catch {
        setError('API 地址须为 HTTP(S) 地址，不能包含用户名、密码、查询参数或片段')
        return
      }
    }

    setSaving(true)
    setError(null)
    try {
      const chat = isRecord(systemConfig.chat) ? systemConfig.chat : {}
      const web = isRecord(chat.web) ? chat.web : {}
      const services = Array.isArray(web.services) ? web.services.filter(isRecord) : []
      if (!serviceName && services.some((item) => asString(item.name) === name)) {
        setError('服务名称已存在')
        setSaving(false)
        return
      }
      if (serviceName && serviceName !== name && services.some((item) => asString(item.name) === name)) {
        setError('服务名称已存在')
        setSaving(false)
        return
      }
      const entry: WebServiceEntry = {
        name,
        adapter: form.adapter,
        base_url: form.base_url.trim(),
        api_key: apiKey || existingKey,
        timeout,
        search_depth: form.search_depth,
        extract_depth: form.extract_depth,
      }
      const index = services.findIndex((item) => asString(item.name) === serviceName)
      const nextServices = services.map((item) => ({ ...item }))
      if (index >= 0) nextServices[index] = { ...nextServices[index], ...entry }
      else nextServices.push({ ...entry })
      const modelRouting = isRecord(chat.model_routing) ? chat.model_routing : null
      if (modelRouting && serviceName && serviceName !== name && modelRouting.web_search === serviceName) {
        modelRouting.web_search = name
      }
      await persist(nextServices, previewChars)
      toast.success(serviceName ? '联网服务已保存' : '联网服务已添加')
      onOpenChange(false)
      await onSaved()
    } catch (saveError) {
      setError(getApiErrorMessage(saveError, '保存联网服务失败'))
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    setDeleting(true)
    setError(null)
    try {
      const chat = isRecord(systemConfig.chat) ? systemConfig.chat : {}
      const web = isRecord(chat.web) ? chat.web : {}
      const services = Array.isArray(web.services) ? web.services.filter(isRecord) : []
      const nextServices = services
        .filter((item) => asString(item.name) !== serviceName)
        .map((item) => ({ ...item }))
      const modelRouting = isRecord(chat.model_routing) ? chat.model_routing : null
      if (modelRouting && modelRouting.web_search === serviceName) modelRouting.web_search = ''
      const previewChars = asNumber(web.preview_chars, 4000)
      await persist(nextServices, previewChars)
      toast.success('联网服务已删除')
      setConfirmDelete(false)
      onOpenChange(false)
      await onSaved()
    } catch (deleteError) {
      setError(getApiErrorMessage(deleteError, '删除联网服务失败'))
    } finally {
      setDeleting(false)
    }
  }

  const adapter = WEB_ADAPTERS.find((item) => item.value === form.adapter)

  return (
    <>
      <Dialog open={open} onOpenChange={(next) => (!saving && !deleting ? onOpenChange(next) : undefined)}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{serviceName ? `编辑联网服务 · ${serviceName}` : '添加联网服务'}</DialogTitle>
            <DialogDescription>
              联网搜索服务保存在 system.chat.web.services；密钥只显示是否已配置，留空保留原密钥。
            </DialogDescription>
          </DialogHeader>

          {loading ? (
            <LoadingBlock label="正在读取联网服务…" rows={2} />
          ) : loadError ? (
            <ErrorBlock message={loadError} onRetry={() => void load()} />
          ) : (
            <>
              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <div className="grid gap-4">
                <div className="space-y-1.5">
                  <Label htmlFor="web-name">服务名称</Label>
                  <Input
                    id="web-name"
                    value={form.name}
                    placeholder="例如：日常搜索"
                    onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>服务商</Label>
                  <Select
                    value={form.adapter}
                    onValueChange={(value) => setForm((prev) => ({ ...prev, adapter: value }))}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {WEB_ADAPTERS.map((item) => (
                        <SelectItem key={item.value} value={item.value}>
                          {item.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <Label htmlFor="web-key">API Key</Label>
                    <span className="text-2xs text-muted-foreground">
                      {hasExistingKey ? '已配置 · 留空保留' : '未配置'}
                    </span>
                  </div>
                  <Input
                    id="web-key"
                    type="password"
                    autoComplete="new-password"
                    value={form.api_key}
                    placeholder={hasExistingKey ? '留空则保持原密钥不变' : '粘贴服务密钥'}
                    onChange={(event) => setForm((prev) => ({ ...prev, api_key: event.target.value }))}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="web-base-url">API 地址</Label>
                  <Input
                    id="web-base-url"
                    value={form.base_url}
                    placeholder={`${adapter?.baseUrl ?? 'https://api.example.com'}（留空用官方地址）`}
                    onChange={(event) => setForm((prev) => ({ ...prev, base_url: event.target.value }))}
                  />
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="web-timeout">请求超时（秒）</Label>
                    <Input
                      id="web-timeout"
                      type="number"
                      min={1}
                      max={300}
                      value={form.timeout}
                      onChange={(event) => setForm((prev) => ({ ...prev, timeout: event.target.value }))}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="web-preview">内容预览字数</Label>
                    <Input
                      id="web-preview"
                      type="number"
                      min={500}
                      max={12000}
                      step={500}
                      value={form.preview_chars}
                      onChange={(event) => setForm((prev) => ({ ...prev, preview_chars: event.target.value }))}
                    />
                  </div>
                  {form.adapter === 'tavily' && (
                    <>
                      <div className="space-y-1.5">
                        <Label>搜索深度</Label>
                        <Select
                          value={form.search_depth}
                          onValueChange={(value) => setForm((prev) => ({ ...prev, search_depth: value }))}
                        >
                          <SelectTrigger>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="basic">基础</SelectItem>
                            <SelectItem value="advanced">高级</SelectItem>
                            <SelectItem value="fast">快速</SelectItem>
                            <SelectItem value="ultra-fast">极速</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                      <div className="space-y-1.5">
                        <Label>提取深度</Label>
                        <Select
                          value={form.extract_depth}
                          onValueChange={(value) => setForm((prev) => ({ ...prev, extract_depth: value }))}
                        >
                          <SelectTrigger>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="basic">基础</SelectItem>
                            <SelectItem value="advanced">高级</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                    </>
                  )}
                </div>
              </div>

              <DialogFooter className="gap-2 sm:justify-between">
                <div>
                  {serviceName && (
                    <Button
                      variant="outline"
                      className="text-destructive"
                      onClick={() => setConfirmDelete(true)}
                      disabled={saving || deleting}
                    >
                      <Trash2 className="h-4 w-4" />
                      删除
                    </Button>
                  )}
                </div>
                <div className="flex gap-2">
                  <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving || deleting}>
                    取消
                  </Button>
                  <Button onClick={() => void save()} disabled={saving || deleting}>
                    {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : serviceName ? <Save className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
                    {saving ? '保存中…' : '保存'}
                  </Button>
                </div>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="删除联网服务"
        description={`确认删除「${serviceName ?? ''}」？正在作为联网搜索服务使用时会同时取消选用。`}
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void remove()}
      />
    </>
  )
}
