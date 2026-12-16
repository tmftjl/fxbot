import { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  Bot,
  Copy,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  ShieldAlert,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

import { ConfigForm, type ConfigFieldDefinition, type ConfigValue } from '@/components/config'
import { PinnedPage, headerActionRowClass } from '@/components/layout/PinnedPage'
import {
  Alert,
  AlertDescription,
  AlertTitle,
} from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible'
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
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import { copyText } from '@/lib/clipboard'
import {
  adaptersApi,
  type AdapterConfigResponse,
  type AdapterStatus,
  type QQBotPayload,
  type RuntimeConfigPayload,
} from '@/lib/api/ops'

const DEFAULT_INTENTS = (1 << 24) | (1 << 25) | (1 << 26) | (1 << 27)
const DEFAULT_API_BASE = 'https://api.bot.qq.com'
const DEFAULT_AUTH_URL = 'https://api.bot.qq.com/app/getAppAccessToken'

interface IntentOption {
  bit: number
  label: string
  help: string
}

const INTENT_OPTIONS: IntentOption[] = [
  { bit: 1 << 24, label: '群成员变动', help: '群成员加入/退出、入群申请；入群验证和退群欢迎需要。' },
  { bit: 1 << 25, label: '群与 C2C 消息', help: '群聊 @机器人、群消息和私聊消息；QQ 群机器人必需。' },
  { bit: 1 << 26, label: '交互事件', help: '按钮、菜单等交互回调。' },
  { bit: 1 << 27, label: '消息审核', help: '消息审核结果事件。' },
]

const CHANNEL_INTENT_OPTIONS: IntentOption[] = [
  { bit: 1 << 0, label: '频道事件', help: '频道创建、更新、删除等。' },
  { bit: 1 << 1, label: '频道成员', help: '频道成员加入/退出。' },
  { bit: 1 << 9, label: '频道消息（私域）', help: '私域机器人的频道消息。' },
  { bit: 1 << 10, label: '频道表情表态', help: '频道消息的表情表态。' },
  { bit: 1 << 12, label: '频道私信', help: '频道私信消息。' },
  { bit: 1 << 18, label: '开放论坛事件', help: '开放论坛主题、帖子和回复。' },
  { bit: 1 << 19, label: '音视频成员', help: '音视频频道成员事件。' },
  { bit: 1 << 28, label: '论坛事件', help: '频道论坛主题和回复。' },
  { bit: 1 << 29, label: '音频动作', help: '音频播放及上下麦事件。' },
  { bit: 1 << 30, label: '公域频道消息', help: '公域机器人的频道 @ 消息。' },
]

const INTENT_OPTIONS_ALL = [...INTENT_OPTIONS, ...CHANNEL_INTENT_OPTIONS]
const INTENT_MASK = INTENT_OPTIONS_ALL.reduce((mask, option) => mask | option.bit, 0)

const ONEBOT_FIELDS: ConfigFieldDefinition[] = [
  {
    key: 'token',
    type: 'secret',
    label: '访问令牌',
    description:
      'OneBot V11/V12 连接时的 Authorization: Bearer 令牌。留空表示不鉴权；保存新令牌会主动断开现有 OneBot 连接，客户端需改用新令牌重连。',
    placeholder: '留空表示不校验',
  },
  { key: 'host', type: 'text', label: '监听地址', placeholder: '127.0.0.1' },
  { key: 'port', type: 'number', label: '监听端口', min: 1, max: 65535, step: 1 },
  {
    key: 'action_timeout',
    type: 'number',
    label: '动作超时（秒）',
    description: '单次平台动作等待响应的最长时间。',
    min: 0.1,
    step: 0.1,
  },
  {
    key: 'max_pending',
    type: 'number',
    label: '待处理容量',
    description: '有界事件队列的容量上限。',
    min: 1,
    step: 1,
  },
  {
    key: 'close_timeout',
    type: 'number',
    label: '关闭超时（秒）',
    description: '断开连接时等待关闭握手的最长时间。',
    min: 0.1,
    step: 0.1,
  },
]

interface BotDraft {
  app_id: string
  secret: string
  mode: 'webhook' | 'websocket'
  bot_user_id: string
  intents: number
  verify_webhook: boolean
  shard_index: string
  shard_total: string
  gateway_url: string
  api_base: string
  auth_url: string
}

interface OneBotAccount {
  key: string
  adapter: string
  selfId: string
  online: boolean
}

function emptyDraft(): BotDraft {
  return {
    app_id: '',
    secret: '',
    mode: 'websocket',
    bot_user_id: '',
    intents: DEFAULT_INTENTS,
    verify_webhook: true,
    shard_index: '',
    shard_total: '',
    gateway_url: '',
    api_base: DEFAULT_API_BASE,
    auth_url: DEFAULT_AUTH_URL,
  }
}

function isConflict(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409
}

function maskSecret(secret: string): string {
  if (!secret) return '未填写'
  if (secret.length <= 6) return '••••••'
  return `${secret.slice(0, 3)}••••${secret.slice(-3)}`
}

function statusClass(active: boolean, danger = false): string {
  if (danger) return 'bg-muted-foreground/50'
  return active ? 'bg-emerald-500' : 'bg-muted-foreground/50'
}

function StatusText({ active, label }: { active: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${statusClass(active)}`} />
      {label}
    </span>
  )
}

export default function AdaptersPage() {
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [config, setConfig] = useState<RuntimeConfigPayload | null>(null)
  const [applied, setApplied] = useState<RuntimeConfigPayload | null>(null)
  const [revision, setRevision] = useState('')
  const [online, setOnline] = useState<AdapterStatus[]>([])
  const [warning, setWarning] = useState('')
  const [initialListen, setInitialListen] = useState<{ host: string; port: number } | null>(null)
  const [conflict, setConflict] = useState(false)
  const [saving, setSaving] = useState(false)
  const [switching, setSwitching] = useState('')
  const [botSaving, setBotSaving] = useState(false)

  const [botOpen, setBotOpen] = useState(false)
  const [editingAppId, setEditingAppId] = useState<string | null>(null)
  const [draft, setDraft] = useState<BotDraft>(emptyDraft)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [removingAppId, setRemovingAppId] = useState<string | null>(null)

  function applyResponse(data: AdapterConfigResponse, preserveLocal: boolean) {
    setApplied(data.config)
    setConfig((previous) =>
      preserveLocal && previous
        ? {
            ...data.config,
            token: previous.token,
            host: previous.host,
            port: previous.port,
            action_timeout: previous.action_timeout,
            max_pending: previous.max_pending,
            close_timeout: previous.close_timeout,
          }
        : data.config,
    )
    setRevision(data.revision)
    setOnline(Array.isArray(data.online) ? data.online : [])
    setWarning(data.warning ?? '')
  }

  async function loadConfig() {
    setLoading(true)
    setError(null)
    try {
      const data = await adaptersApi.get()
      applyResponse(data, false)
      setInitialListen((previous) =>
        previous ?? { host: data.config.host, port: data.config.port },
      )
      setLoaded(true)
      setConflict(false)
    } catch (loadError) {
      setError(loadError)
      if (loaded) toast.error(getApiErrorMessage(loadError, '重新加载适配器配置失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadConfig()
    // 页面只加载一次；重新加载由按钮触发。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const dirty = useMemo(
    () => Boolean(config && applied && JSON.stringify(config) !== JSON.stringify(applied)),
    [config, applied],
  )

  const restartNeeded = useMemo(
    () =>
      Boolean(
        config &&
          initialListen &&
          (config.host !== initialListen.host || config.port !== initialListen.port),
      ),
    [config, initialListen],
  )

  const disabledKeys = useMemo(() => new Set(config?.disabled_bots ?? []), [config])
  const onlineKeys = useMemo(
    () => new Set(online.map((item) => `${item.adapter}:${item.self_id}`)),
    [online],
  )

  const onlineOnebot = online.filter((item) => item.adapter.startsWith('onebot'))

  const onebotAccounts = useMemo<OneBotAccount[]>(() => {
    const rows = new Map<string, OneBotAccount>()
    for (const item of online) {
      if (!item.adapter.startsWith('onebot')) continue
      const key = `${item.adapter}:${item.self_id}`
      rows.set(key, { key, adapter: item.adapter, selfId: item.self_id, online: true })
    }
    for (const key of disabledKeys) {
      if (!key.startsWith('onebot') || rows.has(key)) continue
      const index = key.indexOf(':')
      rows.set(key, {
        key,
        adapter: key.slice(0, index),
        selfId: key.slice(index + 1),
        online: false,
      })
    }
    return [...rows.values()].sort(
      (a, b) => a.adapter.localeCompare(b.adapter) || a.selfId.localeCompare(b.selfId),
    )
  }, [online, disabledKeys])

  const qqBots = useMemo(
    () =>
      Object.entries(config?.qq_bots ?? {})
        .map(([appId, bot]) => ({ appId, bot }))
        .sort((a, b) => {
          const left = Number(a.appId)
          const right = Number(b.appId)
          if (Number.isFinite(left) && Number.isFinite(right) && left !== right) return left - right
          return a.appId.localeCompare(b.appId)
        }),
    [config],
  )

  const onebotEndpoint = config ? `ws://127.0.0.1:${config.port}/onebot/v11/ws` : ''

  function handleOneBotChange(key: string, value: ConfigValue) {
    setConfig((previous) => {
      if (!previous) return previous
      const next: RuntimeConfigPayload = { ...previous }
      if (key === 'token' || key === 'host') {
        next[key] = typeof value === 'string' ? value : String(value ?? '')
      } else if (key === 'port' || key === 'max_pending') {
        next[key] = typeof value === 'number' ? value : 0
      } else if (key === 'action_timeout' || key === 'close_timeout') {
        next[key] = typeof value === 'number' ? value : 0
      }
      return next
    })
  }

  function validateConfig(value: RuntimeConfigPayload): string {
    if (!value.host.trim()) return '监听地址不能为空'
    if (!Number.isInteger(value.port) || value.port <= 0 || value.port > 65535) {
      return '监听端口必须在 1-65535 之间'
    }
    if (value.token !== value.token.trim()) return 'OneBot 令牌不能包含首尾空白'
    if (!(value.action_timeout > 0) || !Number.isFinite(value.action_timeout)) {
      return '动作超时必须为有限正数'
    }
    if (!Number.isInteger(value.max_pending) || value.max_pending <= 0) {
      return '待处理容量必须为正整数'
    }
    if (!(value.close_timeout > 0) || !Number.isFinite(value.close_timeout)) {
      return '关闭超时必须为有限正数'
    }
    for (const [appId, bot] of Object.entries(value.qq_bots)) {
      if (!bot.secret) return `AppID ${appId} 的 Secret 不能为空`
    }
    return ''
  }

  async function save() {
    if (!config || saving) return
    const normalized: RuntimeConfigPayload = { ...config, host: config.host.trim() }
    const invalid = validateConfig(normalized)
    if (invalid) {
      toast.warning(invalid)
      return
    }
    const rotatesToken = normalized.token !== applied?.token
    setSaving(true)
    try {
      const data = await adaptersApi.save(normalized, revision)
      applyResponse(data, false)
      setConflict(false)
      toast.success('适配器配置已保存')
      if (rotatesToken) {
        toast.info('OneBot 令牌已更新；已有连接会被断开，客户端重连时需要使用新令牌')
      }
      if (data.warning) toast.warning(data.warning)
    } catch (saveError) {
      if (isConflict(saveError)) {
        setConflict(true)
        toast.error(getApiErrorMessage(saveError, '配置已被修改，请刷新后重试'))
      } else {
        toast.error(getApiErrorMessage(saveError, '保存失败'))
      }
    } finally {
      setSaving(false)
    }
  }

  async function toggleAccount(adapter: string, selfId: string, enabled: boolean) {
    if (!config || switching) return
    const key = `${adapter}:${selfId}`
    const previous = config.disabled_bots ?? []
    setConfig((current) =>
      current
        ? {
            ...current,
            disabled_bots: enabled
              ? previous.filter((item) => item !== key)
              : [...previous.filter((item) => item !== key), key],
          }
        : current,
    )
    setSwitching(key)
    try {
      const data = await adaptersApi.switchBot(key, enabled)
      applyResponse(data, true)
      toast.success(enabled ? `已启用账号 ${key}` : `已停用账号 ${key}`)
      if (data.warning) toast.warning(data.warning)
    } catch (switchError) {
      setConfig((current) => (current ? { ...current, disabled_bots: previous } : current))
      toast.error(getApiErrorMessage(switchError, '切换开关失败'))
    } finally {
      setSwitching('')
    }
  }

  async function saveBots(bots: Record<string, QQBotPayload>): Promise<boolean> {
    if (!applied || botSaving) return false
    setBotSaving(true)
    try {
      const data = await adaptersApi.save({ ...applied, qq_bots: bots }, revision)
      applyResponse(data, true)
      toast.success('QQ Bot 配置已保存并生效')
      if (data.warning) toast.warning(data.warning)
      return true
    } catch (saveError) {
      if (isConflict(saveError)) {
        setConflict(true)
        toast.error(getApiErrorMessage(saveError, '配置已被修改，请刷新后重试'))
      } else {
        toast.error(getApiErrorMessage(saveError, '保存 QQ Bot 配置失败'))
      }
      return false
    } finally {
      setBotSaving(false)
    }
  }

  function openAddBot() {
    if (botSaving) return
    setEditingAppId(null)
    setAdvancedOpen(false)
    setDraft(emptyDraft())
    setBotOpen(true)
  }

  function openEditBot(appId: string) {
    const bot = config?.qq_bots[appId]
    if (!bot) return
    const shard = Array.isArray(bot.shard) ? bot.shard : null
    setEditingAppId(appId)
    setAdvancedOpen(false)
    setDraft({
      app_id: appId,
      secret: bot.secret,
      mode: bot.mode,
      bot_user_id: bot.bot_user_id || '',
      intents: bot.intents,
      verify_webhook: bot.verify_webhook ?? true,
      shard_index: shard ? String(shard[0]) : '',
      shard_total: shard ? String(shard[1]) : '',
      gateway_url: bot.gateway_url || '',
      api_base: bot.api_base || DEFAULT_API_BASE,
      auth_url: bot.auth_url || DEFAULT_AUTH_URL,
    })
    setBotOpen(true)
  }

  function validateDraft(): string {
    const appId = draft.app_id.trim()
    if (!appId) return 'AppID 不能为空'
    if (!draft.secret) return 'Secret 不能为空'
    if (!Number.isInteger(draft.intents)) return '权限掩码必须是整数'
    const hasIndex = draft.shard_index.trim() !== ''
    const hasTotal = draft.shard_total.trim() !== ''
    if (hasIndex !== hasTotal) return '分片序号和分片总数需要同时填写'
    if (hasIndex && hasTotal) {
      if (!/^\d+$/.test(draft.shard_index) || !/^\d+$/.test(draft.shard_total)) {
        return '分片序号和分片总数必须是整数'
      }
    }
    if (draft.gateway_url.trim() && !/^wss?:\/\//.test(draft.gateway_url.trim())) {
      return '自定义网关地址必须使用 ws:// 或 wss://'
    }
    if (!/^https?:\/\//.test(draft.api_base.trim()) || !/^https?:\/\//.test(draft.auth_url.trim())) {
      return '接口地址和鉴权地址必须使用 http:// 或 https://'
    }
    if (
      editingAppId === null &&
      config &&
      Object.prototype.hasOwnProperty.call(config.qq_bots, appId)
    ) {
      return '该 AppID 已存在'
    }
    return ''
  }

  async function confirmBot() {
    if (botSaving) return
    const invalid = validateDraft()
    if (invalid) {
      toast.warning(invalid)
      return
    }
    const appId = draft.app_id.trim()
    const payload: QQBotPayload = {
      secret: draft.secret,
      mode: draft.mode,
      bot_user_id: draft.bot_user_id.trim(),
      intents: draft.intents,
      verify_webhook: draft.verify_webhook,
      api_base: draft.api_base.trim(),
      auth_url: draft.auth_url.trim(),
    }
    if (draft.shard_index.trim() !== '' && draft.shard_total.trim() !== '') {
      payload.shard = [Number(draft.shard_index), Number(draft.shard_total)]
    }
    if (draft.gateway_url.trim()) payload.gateway_url = draft.gateway_url.trim()
    const bots = { ...(applied?.qq_bots ?? {}), [appId]: payload }
    if (editingAppId !== null && editingAppId !== appId) delete bots[editingAppId]
    if (await saveBots(bots)) setBotOpen(false)
  }

  async function confirmRemoveBot() {
    if (!removingAppId) return
    const bots = { ...(applied?.qq_bots ?? {}) }
    delete bots[removingAppId]
    const ok = await saveBots(bots)
    if (ok) setRemovingAppId(null)
  }

  async function copyEndpoint() {
    if (!onebotEndpoint) return
    if (await copyText(onebotEndpoint)) {
      toast.success('已复制 OneBot 连接地址')
    } else {
      toast.error('复制失败，请手动选择地址')
    }
  }

  function toggleIntent(bit: number) {
    setDraft((current) => ({ ...current, intents: current.intents ^ bit }))
  }

  const residualIntents = draft.intents & ~INTENT_MASK

  function qqStatus(appId: string, mode: string): string {
    if (disabledKeys.has(`qq:${appId}`)) return '已停用'
    if (onlineKeys.has(`qq:${appId}`)) return '在线'
    return mode === 'webhook' ? '待事件' : '离线'
  }

  const header = (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold tracking-tight">适配器配置</h1>
        <p className="text-sm text-muted-foreground">
          OneBot 接入令牌、监听参数与 QQ 官方 Bot 凭证。保存后令牌与 QQ 凭证立即生效，监听地址需重启。
        </p>
      </div>
      <div className={headerActionRowClass}>
        <Button
          type="button"
          variant="outline"
          disabled={loading || saving || botSaving || Boolean(switching)}
          onClick={() => void loadConfig()}
        >
          <RefreshCw className="h-4 w-4" />
          重新加载
        </Button>
        <Button
          type="button"
          disabled={!loaded || !dirty || loading || saving || botSaving || Boolean(switching)}
          onClick={() => void save()}
        >
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          {saving ? '保存中…' : '保存'}
        </Button>
      </div>
    </div>
  )

  if (!loaded) {
    return (
      <PinnedPage header={header}>
        {error ? (
          <Alert variant="destructive">
            <ShieldAlert className="h-4 w-4" />
            <AlertTitle>加载适配器配置失败</AlertTitle>
            <AlertDescription className="space-y-2">
              <p>{getApiErrorMessage(error, '请确认后端服务可用后重试')}</p>
              <Button type="button" variant="outline" size="sm" onClick={() => void loadConfig()}>
                <RefreshCw className="h-4 w-4" />
                重试
              </Button>
            </AlertDescription>
          </Alert>
        ) : (
          <Card>
            <CardContent className="space-y-3 p-4 sm:p-6">
              <Skeleton className="h-10 w-1/3" />
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-10 w-1/2" />
              <Skeleton className="h-40 w-full" />
            </CardContent>
          </Card>
        )}
      </PinnedPage>
    )
  }

  if (!config) {
    return (
      <PinnedPage header={header}>
        <Card>
          <CardContent className="px-4 py-10 text-center text-sm text-muted-foreground sm:px-6 sm:py-10">
            暂无适配器配置
          </CardContent>
        </Card>
      </PinnedPage>
    )
  }

  return (
    <PinnedPage header={header}>
      {error != null && (
        <Alert variant="destructive">
          <ShieldAlert className="h-4 w-4" />
          <AlertTitle>重新加载失败</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>{getApiErrorMessage(error, '请确认后端服务可用后重试')}</p>
            <Button type="button" variant="outline" size="sm" onClick={() => void loadConfig()}>
              <RefreshCw className="h-4 w-4" />
              重试
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {warning && (
        <Alert variant="warning">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>运行时提示</AlertTitle>
          <AlertDescription>{warning}</AlertDescription>
        </Alert>
      )}
      {conflict && (
        <Alert variant="destructive">
          <ShieldAlert className="h-4 w-4" />
          <AlertTitle>保存冲突</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>配置已在其他页面被修改，当前草稿已保留，未覆盖服务器版本。请重新加载后再决定是否保存。</p>
            <Button type="button" variant="outline" size="sm" onClick={() => void loadConfig()}>
              <RefreshCw className="h-4 w-4" />
              重新加载配置（丢弃当前草稿）
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {restartNeeded && (
        <Alert variant="warning">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>需要重启</AlertTitle>
          <AlertDescription>监听地址或端口已修改，保存后需要重启 FxBot 才会使用新的监听地址。</AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 space-y-0">
          <div>
            <CardTitle className="text-base">OneBot 接入</CardTitle>
            <CardDescription>
              NapCat 等 OneBot V11/V12 实现通过反向 WebSocket 连接到本机。
            </CardDescription>
          </div>
          <Badge variant={onlineOnebot.length > 0 ? 'default' : 'secondary'}>
            {onlineOnebot.length > 0 ? `${onlineOnebot.length} 个在线` : '暂无在线连接'}
          </Badge>
        </CardHeader>
        <CardContent className="space-y-4">
          <ConfigForm
            fields={ONEBOT_FIELDS}
            columns={3}
            values={{
              token: config.token,
              host: config.host,
              port: config.port,
              action_timeout: config.action_timeout,
              max_pending: config.max_pending,
              close_timeout: config.close_timeout,
            }}
            onChange={handleOneBotChange}
          />

          <div className="space-y-1.5">
            <Label>反向 WebSocket 地址</Label>
            <div className="flex flex-wrap items-center gap-2">
              <code className="min-w-0 break-all rounded-md border border-border/60 bg-muted/40 px-2.5 py-1.5 text-xs text-muted-foreground">
                {onebotEndpoint}
              </code>
              <Button type="button" variant="outline" size="sm" onClick={() => void copyEndpoint()}>
                <Copy className="h-3.5 w-3.5" />
                复制
              </Button>
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground">
              V12 使用 <code>/onebot/v12/{'{platform}'}/{'{bot_id}'}/ws</code>；连接时需要在请求头携带{' '}
              <code>Authorization: Bearer &lt;令牌&gt;</code>。这里固定显示本机地址 127.0.0.1，远程连接请换成服务器实际 IP。
            </p>
          </div>

          {online.length > 0 && (
            <div className="space-y-1.5">
              <Label>在线 Bot</Label>
              <div className="flex flex-wrap gap-1.5">
                {online.map((item) => (
                  <Badge key={`${item.adapter}:${item.self_id}`} variant="secondary">
                    {item.adapter}:{item.self_id}
                  </Badge>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2">
            <Label>账号开关</Label>
            {onebotAccounts.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                暂无在线或已停用的 OneBot 账号。账号连接后会出现在这里。
              </p>
            ) : (
              <div className="overflow-x-auto rounded-md border border-border/60">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-20">开关</TableHead>
                      <TableHead>账号</TableHead>
                      <TableHead className="w-28">状态</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {onebotAccounts.map((row) => {
                      const disabled = disabledKeys.has(row.key)
                      const label = disabled ? '已停用' : row.online ? '在线' : '离线'
                      return (
                        <TableRow key={row.key}>
                          <TableCell>
                            <Switch
                              checked={!disabled}
                              disabled={Boolean(switching) && switching !== row.key}
                              onCheckedChange={(checked) =>
                                void toggleAccount(row.adapter, row.selfId, checked)
                              }
                            />
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            {row.adapter} · {row.selfId}
                          </TableCell>
                          <TableCell>
                            <StatusText active={row.online && !disabled} label={label} />
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </div>
            )}
            <p className="text-xs text-muted-foreground">
              开关即时生效；关闭后保持连接，但该账号收到的消息不再交给插件处理。
            </p>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 space-y-0">
          <div>
            <CardTitle className="text-base">QQ 官方 Bot</CardTitle>
            <CardDescription>
              每个 AppID 只能选择 Webhook 或 WebSocket 一种接入方式；Secret 只用于本地验签和换取 access token。
            </CardDescription>
          </div>
          <Button type="button" size="sm" disabled={botSaving} onClick={openAddBot}>
            <Plus className="h-4 w-4" />
            添加 Bot
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {qqBots.length === 0 ? (
            <div className="flex flex-col items-center gap-2 rounded-md border border-dashed border-border/70 py-8 text-sm text-muted-foreground">
              <Bot className="h-6 w-6" />
              还没有配置 QQ 官方 Bot
            </div>
          ) : (
            <div className="overflow-x-auto rounded-md border border-border/60">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-20">开关</TableHead>
                    <TableHead>AppID</TableHead>
                    <TableHead className="w-28">接入方式</TableHead>
                    <TableHead className="w-24">状态</TableHead>
                    <TableHead>Secret</TableHead>
                    <TableHead>Bot 用户 ID</TableHead>
                    <TableHead className="w-36 text-right">操作</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {qqBots.map(({ appId, bot }) => {
                    const disabled = disabledKeys.has(`qq:${appId}`)
                    const status = qqStatus(appId, bot.mode)
                    const onlineNow = onlineKeys.has(`qq:${appId}`) && !disabled
                    return (
                      <TableRow key={appId}>
                        <TableCell>
                          <Switch
                            checked={!disabled}
                            disabled={Boolean(switching) && switching !== `qq:${appId}`}
                            onCheckedChange={(checked) =>
                              void toggleAccount('qq', appId, checked)
                            }
                          />
                        </TableCell>
                        <TableCell className="font-mono text-xs">{appId}</TableCell>
                        <TableCell>
                          <Badge variant={bot.mode === 'websocket' ? 'default' : 'secondary'}>
                            {bot.mode === 'websocket' ? 'WebSocket' : 'Webhook'}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <StatusText active={onlineNow} label={status} />
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono text-xs">
                          {maskSecret(bot.secret)}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {bot.bot_user_id || '自动获取'}
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-1">
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              disabled={botSaving}
                              onClick={() => openEditBot(appId)}
                            >
                              <Pencil className="h-3.5 w-3.5" />
                              编辑
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              className="text-destructive hover:text-destructive"
                              disabled={botSaving}
                              onClick={() => setRemovingAppId(appId)}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              删除
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          )}
          <p className="text-xs text-muted-foreground">
            开关即时生效；关闭后保持连接，但该账号收到的消息不再交给插件处理。
          </p>
        </CardContent>
      </Card>

      <Dialog open={botOpen} onOpenChange={(open) => (!botSaving ? setBotOpen(open) : undefined)}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>
              {editingAppId === null ? '添加 QQ Bot' : `编辑 QQ Bot ${editingAppId}`}
            </DialogTitle>
            <DialogDescription>
              保存后会立即落盘并尝试重载 QQ Bot 连接；连接失败时页面会提示重启。
            </DialogDescription>
          </DialogHeader>

          <div className="max-h-[65vh] space-y-4 overflow-y-auto pr-1">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="qq-app-id">
                  AppID <span className="text-destructive">*</span>
                </Label>
                <Input
                  id="qq-app-id"
                  value={draft.app_id}
                  placeholder="QQ 开放平台 AppID"
                  disabled={editingAppId !== null || botSaving}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, app_id: event.target.value }))
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="qq-secret">
                  AppSecret <span className="text-destructive">*</span>
                </Label>
                <Input
                  id="qq-secret"
                  type="password"
                  value={draft.secret}
                  autoComplete="off"
                  placeholder="QQ 开放平台 AppSecret"
                  disabled={botSaving}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, secret: event.target.value }))
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label>接入方式</Label>
                <Select
                  value={draft.mode}
                  disabled={botSaving}
                  onValueChange={(value) =>
                    setDraft((current) => ({
                      ...current,
                      mode: value as BotDraft['mode'],
                    }))
                  }
                >
                  <SelectTrigger aria-label="接入方式">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="websocket">WebSocket</SelectItem>
                    <SelectItem value="webhook">Webhook</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="qq-bot-user-id">Bot 用户 ID</Label>
                <Input
                  id="qq-bot-user-id"
                  value={draft.bot_user_id}
                  placeholder="留空时自动查询"
                  disabled={botSaving}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, bot_user_id: event.target.value }))
                  }
                />
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <Label>功能权限（Intents）</Label>
                <Badge variant="secondary" className="font-mono">
                  {draft.intents}
                </Badge>
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  className="h-auto px-0 text-xs"
                  onClick={() => setDraft((current) => ({ ...current, intents: DEFAULT_INTENTS }))}
                >
                  恢复默认
                </Button>
                {residualIntents !== 0 && (
                  <Button
                    type="button"
                    variant="link"
                    size="sm"
                    className="h-auto px-0 text-xs"
                    onClick={() =>
                      setDraft((current) => ({
                        ...current,
                        intents: current.intents & INTENT_MASK,
                      }))
                    }
                  >
                    清除未列出位（{residualIntents}）
                  </Button>
                )}
              </div>
              <div className="grid gap-1.5 sm:grid-cols-2">
                {INTENT_OPTIONS.map((option) => (
                  <label
                    key={option.bit}
                    className="flex items-start gap-2 rounded-md border border-border/60 px-2.5 py-2 text-xs"
                    title={option.help}
                  >
                    <Checkbox
                      className="mt-0.5"
                      checked={(draft.intents & option.bit) !== 0}
                      disabled={botSaving}
                      onCheckedChange={() => toggleIntent(option.bit)}
                    />
                    <span>{option.label}</span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                默认订阅群成员变动、群与 C2C 消息、交互事件和消息审核。未列出的权限位会原样保留。
              </p>
            </div>

            <Collapsible open={advancedOpen} onOpenChange={setAdvancedOpen}>
              <CollapsibleTrigger asChild>
                <Button type="button" variant="outline" size="sm">
                  {advancedOpen ? '收起高级设置' : '展开高级设置'}
                </Button>
              </CollapsibleTrigger>
              <CollapsibleContent className="space-y-4 pt-3">
                <div className="space-y-1.5">
                  <Label>频道场景权限</Label>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {CHANNEL_INTENT_OPTIONS.map((option) => (
                      <label
                        key={option.bit}
                        className="flex items-start gap-2 rounded-md border border-border/60 px-2.5 py-2 text-xs"
                        title={option.help}
                      >
                        <Checkbox
                          className="mt-0.5"
                          checked={(draft.intents & option.bit) !== 0}
                          disabled={botSaving}
                          onCheckedChange={() => toggleIntent(option.bit)}
                        />
                        <span>{option.label}</span>
                      </label>
                    ))}
                  </div>
                </div>

                <label className="flex items-center gap-2 text-sm">
                  <Switch
                    checked={draft.verify_webhook}
                    disabled={botSaving}
                    onCheckedChange={(checked) =>
                      setDraft((current) => ({ ...current, verify_webhook: checked }))
                    }
                  />
                  <span>Webhook 验签</span>
                  <span className="text-xs text-muted-foreground">
                    （关闭后不再校验回调来源，仅建议可信测试环境使用）
                  </span>
                </label>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="qq-shard-index">分片序号</Label>
                    <Input
                      id="qq-shard-index"
                      type="number"
                      min={0}
                      value={draft.shard_index}
                      placeholder="留空自动"
                      disabled={botSaving}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, shard_index: event.target.value }))
                      }
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="qq-shard-total">分片总数</Label>
                    <Input
                      id="qq-shard-total"
                      type="number"
                      min={0}
                      value={draft.shard_total}
                      placeholder="留空自动"
                      disabled={botSaving}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, shard_total: event.target.value }))
                      }
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="qq-gateway">自定义网关地址（WS / WSS）</Label>
                  <Input
                    id="qq-gateway"
                    value={draft.gateway_url}
                    placeholder="留空使用官方网关"
                    disabled={botSaving}
                    onChange={(event) =>
                      setDraft((current) => ({ ...current, gateway_url: event.target.value }))
                    }
                  />
                </div>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="qq-api-base">接口地址</Label>
                    <Input
                      id="qq-api-base"
                      value={draft.api_base}
                      placeholder={DEFAULT_API_BASE}
                      disabled={botSaving}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, api_base: event.target.value }))
                      }
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="qq-auth-url">鉴权地址</Label>
                    <Input
                      id="qq-auth-url"
                      value={draft.auth_url}
                      placeholder={DEFAULT_AUTH_URL}
                      disabled={botSaving}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, auth_url: event.target.value }))
                      }
                    />
                  </div>
                </div>
              </CollapsibleContent>
            </Collapsible>
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              disabled={botSaving}
              onClick={() => setBotOpen(false)}
            >
              取消
            </Button>
            <Button type="button" disabled={botSaving} onClick={() => void confirmBot()}>
              {botSaving && <Loader2 className="h-4 w-4 animate-spin" />}
              {editingAppId === null ? '添加并生效' : '确定并生效'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={removingAppId !== null}
        onOpenChange={(open) => {
          if (!open && !botSaving) setRemovingAppId(null)
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>删除 QQ Bot</AlertDialogTitle>
            <AlertDialogDescription>
              确定删除 QQ Bot「{removingAppId}」？删除后立即生效，相关连接会被移除。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={botSaving}>取消</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={botSaving}
              onClick={(event) => {
                event.preventDefault()
                void confirmRemoveBot()
              }}
            >
              {botSaving ? '删除中…' : '删除'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PinnedPage>
  )
}
