import { useEffect, useMemo, useState } from 'react'
import { Boxes, ChevronDown, Loader2, RefreshCw, RotateCcw, Save, Search, Settings2, ShieldAlert, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'

import { PinnedPage } from '@/components/layout/PinnedPage'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardHeader,
} from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Skeleton } from '@/components/ui/skeleton'
import { SchemaForm } from '@/components/ops/SchemaForm'
import { PermissionLayerEditor, levelLabel, sceneLabel } from '@/components/ops/PermissionLayerEditor'
import { UnsavedChangesGuard } from '@/components/config/UnsavedChangesGuard'
import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import {
  getPath,
  isRecord,
  setPath,
  type ConfigObject,
} from '@/components/ops/schema'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import { cn } from '@/lib/utils'
import {
  configApi,
  metaApi,
  permissionsApi,
  type ConfigCard,
  type ConfigDocument,
  type ConfigTab,
  type PermissionConfig,
  type PermissionLayer,
  type PluginDetails,
} from '@/lib/api/ops'

function isConflict(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409
}

function normalizeLayer(raw: PermissionLayer | undefined): PermissionLayer {
  const layer = {
    enabled: true,
    scene: 'all',
    level: 'member',
    whitelist: { users: [], groups: [] },
    blacklist: { users: [], groups: [] },
    ...(raw ?? {}),
  } as PermissionLayer
  layer.whitelist = { users: [], groups: [], ...(layer.whitelist ?? {}) }
  layer.blacklist = { users: [], groups: [], ...(layer.blacklist ?? {}) }
  return layer
}

export default function ConfigPage() {
  const [tabs, setTabs] = useState<ConfigTab[]>([])
  const [details, setDetails] = useState<Record<string, PluginDetails>>({})
  const [configs, setConfigs] = useState<ConfigDocument>({})
  const [permissions, setPermissions] = useState<PermissionConfig | null>(null)
  const [permissionBaseline, setPermissionBaseline] = useState('')
  const [commandNames, setCommandNames] = useState<Record<string, Record<string, string>>>({})
  const [revisions, setRevisions] = useState<Record<string, string>>({})
  const [activeKey, setActiveKey] = useState('')
  const [activeCardKey, setActiveCardKey] = useState('')
  const [cardMenuOpen, setCardMenuOpen] = useState(false)
  const [cardQuery, setCardQuery] = useState('')
  const [search, setSearch] = useState('')
  const [baseline, setBaseline] = useState('')
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [conflict, setConflict] = useState(false)
  const [saving, setSaving] = useState(false)
  const [confirmReload, setConfirmReload] = useState(false)

  const allTabs = useMemo<ConfigTab[]>(() => {
    const configured = new Set(tabs.map((tab) => tab.key))
    const known = new Set(Object.keys(details))
    const permissionOnly = Object.keys(permissions?.sub_plugins ?? {})
      .filter(
        (key) =>
          !configured.has(key) &&
          key !== 'system' &&
          (key === 'chat' || key === 'runtime' || known.has(key)),
      )
      .sort((left, right) => {
        const leftName = details[left]?.name || left
        const rightName = details[right]?.name || right
        return leftName.localeCompare(rightName, 'zh-CN')
      })
      .map<ConfigTab>((key) => ({
        key,
        title: details[key]?.name || key,
        cards: [],
      }))
    return [...tabs, ...permissionOnly]
  }, [tabs, permissions, details])

  const activeTab = useMemo(
    () => allTabs.find((tab) => tab.key === activeKey) ?? null,
    [allTabs, activeKey],
  )
  const activeDetails = activeTab ? details[activeTab.key] : undefined
  const activeName = activeDetails?.name || activeTab?.title || ''
  const cards = Array.isArray(activeTab?.cards) ? activeTab.cards : []
  const activeCard = cards.find((card) => card.key === activeCardKey) ?? cards[0] ?? null

  useEffect(() => {
    setActiveCardKey(cards[0]?.key ?? '__permission__')
    setSearch('')
    // 切换插件时回到该插件的第一个配置卡片；没有配置卡片时默认打开权限配置。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab?.key])

  const filteredSchemas = (activeCard?.schemas ?? []).filter((item) => {
    const keyword = search.trim().toLowerCase()
    if (!keyword) return true
    return (
      item.label.toLowerCase().includes(keyword) ||
      String(item.field ?? '').toLowerCase().includes(keyword)
    )
  })

  const dirty = useMemo(
    () => loaded && JSON.stringify(configs) !== baseline,
    [loaded, configs, baseline],
  )
  const isPermissionView = activeCardKey === '__permission__'
  const permissionDirty = useMemo(
    () => Boolean(permissions && JSON.stringify(permissions) !== permissionBaseline),
    [permissions, permissionBaseline],
  )
  const anyDirty = dirty || permissionDirty

  function mutatePermission(recipe: (draft: PermissionConfig) => void) {
    setPermissions((previous) => {
      if (!previous) return previous
      const draft = JSON.parse(JSON.stringify(previous)) as PermissionConfig
      recipe(draft)
      return draft
    })
  }

  function updatePermissionLayer(
    pluginId: string | null,
    commandId: string | null,
    layer: PermissionLayer,
  ) {
    mutatePermission((draft) => {
      if (pluginId === null) {
        draft.top = layer
        return
      }
      const plugin = draft.sub_plugins[pluginId]
      if (!plugin) return
      if (commandId === null) plugin.top = layer
      else if (plugin.commands[commandId]) plugin.commands[commandId] = layer
    })
  }

  async function loadAll() {
    setLoading(true)
    setError(null)
    try {
      const [tabsData, snapshot, pluginDetails, permissionsData, commands] = await Promise.all([
        configApi.getTabs(),
        configApi.getConfig(),
        metaApi.details().catch(() => ({} as Record<string, PluginDetails>)),
        permissionsApi.get().catch(() => null),
        metaApi.commands().catch(() => ({} as Record<string, Record<string, string>>)),
      ])
      const safeTabs = Array.isArray(tabsData) ? tabsData : []
      setTabs(safeTabs)
      setDetails(pluginDetails ?? {})
      if (permissionsData) {
        const normalized: PermissionConfig = {
          ...permissionsData,
          top: normalizeLayer(permissionsData.top),
          sub_plugins: Object.fromEntries(
            Object.entries(permissionsData.sub_plugins ?? {}).map(([key, plugin]) => [
              key,
              {
                ...plugin,
                top: normalizeLayer(plugin.top),
                commands: Object.fromEntries(
                  Object.entries(plugin.commands ?? {}).map(([command, layer]) => [
                    command,
                    normalizeLayer(layer),
                  ]),
                ),
              },
            ]),
          ),
        }
        setPermissions(normalized)
        setPermissionBaseline(JSON.stringify(normalized))
      }
      setCommandNames(commands ?? {})
      setConfigs(snapshot.configs)
      setRevisions(snapshot.revisions)
      setBaseline(JSON.stringify(snapshot.configs))
      const availableKeys = new Set([
        ...safeTabs.map((tab) => tab.key),
        ...Object.keys(permissionsData?.sub_plugins ?? {}),
      ])
      setActiveKey((previous) =>
        availableKeys.has(previous) ? previous : (safeTabs[0]?.key ?? ''),
      )
      setConflict(false)
      setLoaded(true)
    } catch (loadError) {
      setError(loadError)
      if (loaded) toast.error(getApiErrorMessage(loadError, '重新加载配置失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadAll()
    // 初始化只执行一次，重新加载由按钮触发。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function reload() {
    if (dirty) setConfirmReload(true)
    else void loadAll()
  }

  const tabRoot = useMemo<ConfigObject>(() => {
    if (!activeTab?.dataKey) return configs
    const value = getPath(configs, activeTab.dataKey)
    return isRecord(value) ? value : {}
  }, [activeTab, configs])

  function cardValues(card: ConfigCard): ConfigObject {
    const value = getPath(tabRoot, card.key)
    return isRecord(value) ? value : {}
  }

  function updateCard(card: ConfigCard, next: ConfigObject) {
    setConfigs((previous) => {
      if (!activeTab?.dataKey) return setPath(previous, card.key, next)
      const rootValue = getPath(previous, activeTab.dataKey)
      const root = isRecord(rootValue) ? rootValue : {}
      return setPath(previous, activeTab.dataKey, setPath(root, card.key, next))
    })
  }

  async function save() {
    if (!loaded || saving) return
    setSaving(true)
    try {
      if (isPermissionView) {
        if (!permissions) return
        await permissionsApi.save(permissions)
        setPermissionBaseline(JSON.stringify(permissions))
        toast.success('权限配置已保存')
        return
      }
      const result = await configApi.save(configs, revisions)
      if (result.revisions) {
        setRevisions((previous) => ({ ...previous, ...result.revisions }))
      }
      setBaseline(JSON.stringify(configs))
      setConflict(false)
      toast.success('配置已保存，后端已触发热加载')
    } catch (saveError) {
      if (isConflict(saveError)) {
        setConflict(true)
        toast.error(getApiErrorMessage(saveError, '配置已在其他页面被修改，请刷新后重试'))
      } else {
        toast.error(getApiErrorMessage(saveError, '保存失败'))
      }
    } finally {
      setSaving(false)
    }
  }

  const header = (
    <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
      <div className="min-w-0">
        <h1 className="flex items-center gap-3 text-2xl font-bold tracking-tight">
          <Settings2 className="h-7 w-7 shrink-0 text-primary" />
          插件配置
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">管理已加载插件的参数和服务配置</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {allTabs.length > 0 && (
          <Select value={activeKey} onValueChange={setActiveKey}>
            <SelectTrigger className="h-9 w-full sm:w-[280px]" aria-label="选择插件">
              <SelectValue placeholder="选择插件" />
            </SelectTrigger>
            <SelectContent>
              {allTabs.map((tab) => (
                <SelectItem key={tab.key} value={tab.key}>
                  <span className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded-full bg-primary/15 text-2xs font-semibold text-primary">
                    {(details[tab.key]?.name || tab.title || tab.key).slice(0, 1).toUpperCase()}
                  </span>
                  {details[tab.key]?.name || tab.title}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        <Button
          type="button"
          variant="outline"
          size="icon"
          title="刷新插件列表"
          disabled={loading || saving}
          onClick={reload}
        >
          <RefreshCw className={loading ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={loading || saving}
          onClick={reload}
        >
          <RotateCcw className="h-4 w-4" />
          重载当前插件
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
            <AlertTitle>加载配置失败</AlertTitle>
            <AlertDescription className="space-y-2">
              <p>{getApiErrorMessage(error, '请确认后端服务可用后重试')}</p>
              <Button type="button" variant="outline" size="sm" onClick={reload}>
                <RefreshCw className="h-4 w-4" />
                重试
              </Button>
            </AlertDescription>
          </Alert>
        ) : (
          <Card>
            <CardContent className="space-y-3 p-4 sm:p-6">
              <Skeleton className="h-8 w-1/4" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-48 w-full" />
            </CardContent>
          </Card>
        )}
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
            <Button type="button" variant="outline" size="sm" onClick={reload}>
              <RefreshCw className="h-4 w-4" />
              重试
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {conflict && (
        <Alert variant="destructive">
          <ShieldAlert className="h-4 w-4" />
          <AlertTitle>保存冲突</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>配置已在其他页面被修改，当前草稿已保留，未覆盖服务器版本。请重新加载后再编辑。</p>
            <Button type="button" variant="outline" size="sm" onClick={reload}>
              <RefreshCw className="h-4 w-4" />
              重新加载配置（丢弃当前草稿）
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {!activeTab ? (
        <Card>
          <CardContent className="px-4 py-10 text-center text-sm text-muted-foreground sm:px-6 sm:py-10">
            请选择插件
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center gap-3 space-y-0 border-b border-border/60 p-4 sm:p-5">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary/15 text-lg font-bold text-primary">
              {(activeName || activeTab.key).slice(0, 1).toUpperCase()}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="truncate text-xl font-bold tracking-tight">
                  {activeName || activeTab.key}
                </h2>
                <Badge variant="outline" className="font-mono text-2xs">
                  {activeTab.key}
                </Badge>
              </div>
              <p className="mt-1 truncate text-sm text-muted-foreground">
                已加载插件：{activeName || activeTab.key}
              </p>
            </div>
          </CardHeader>
          <CardContent className="space-y-4 p-4 sm:p-5">
            <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
              <div className="inline-flex w-fit max-w-full flex-wrap items-center gap-1 rounded-lg border border-border/60 bg-muted/30 p-1">
                {cards.length > 0 && (
                  <Popover
                    open={cardMenuOpen}
                    onOpenChange={(open) => {
                      setCardMenuOpen(open)
                      if (!open) setCardQuery('')
                    }}
                  >
                    <PopoverTrigger asChild>
                      <Button
                        type="button"
                        size="sm"
                        variant={isPermissionView ? 'ghost' : 'default'}
                        className="h-9 gap-2 px-3 text-xs"
                      >
                        <Boxes className="h-3.5 w-3.5" />
                        <span className="max-w-[180px] truncate">
                          {activeCard?.title || '选择配置'}
                        </span>
                        <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                      </Button>
                    </PopoverTrigger>
                    <PopoverContent align="start" className="w-64 p-2">
                      <div className="relative mb-2">
                        <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                        <Input
                          value={cardQuery}
                          onChange={(event) => setCardQuery(event.target.value)}
                          placeholder="搜索"
                          aria-label="搜索配置分组"
                          className="h-9 pl-7 text-xs"
                        />
                      </div>
                      <div className="max-h-64 space-y-1 overflow-y-auto">
                        {cards
                          .filter((card) =>
                            !cardQuery.trim() ||
                            card.title.toLowerCase().includes(cardQuery.trim().toLowerCase()),
                          )
                          .map((card) => (
                            <button
                              key={card.key}
                              type="button"
                              onClick={() => {
                                setActiveCardKey(card.key)
                                setSearch('')
                                setCardQuery('')
                                setCardMenuOpen(false)
                              }}
                              className={cn(
                                'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors',
                                !isPermissionView && activeCard?.key === card.key
                                  ? 'bg-accent font-medium text-accent-foreground'
                                  : 'hover:bg-muted/70',
                              )}
                            >
                              <Boxes className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                              <span className="truncate">{card.title}</span>
                            </button>
                          ))}
                        {cards.filter((card) =>
                          !cardQuery.trim() ||
                          card.title.toLowerCase().includes(cardQuery.trim().toLowerCase()),
                        ).length === 0 && (
                          <p className="px-2 py-3 text-center text-xs text-muted-foreground">
                            没有匹配的配置
                          </p>
                        )}
                      </div>
                    </PopoverContent>
                  </Popover>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant={isPermissionView ? 'default' : 'ghost'}
                  className="h-9 gap-2 px-3 text-xs"
                  onClick={() => {
                    setActiveCardKey('__permission__')
                    setSearch('')
                  }}
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  权限配置
                </Button>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative min-w-[200px] flex-1 sm:flex-none">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder={isPermissionView ? '搜索服务或命令' : '搜索配置项'}
                    aria-label={isPermissionView ? '搜索服务或命令' : '搜索配置项'}
                    className="h-9 pl-8 sm:w-64"
                  />
                </div>
                {((isPermissionView && permissionDirty) || (!isPermissionView && dirty)) && (
                  <Badge variant="secondary">未保存修改</Badge>
                )}
                <Button
                  type="button"
                  disabled={
                    !loaded ||
                    saving ||
                    (isPermissionView ? !permissionDirty : !dirty)
                  }
                  onClick={() => void save()}
                >
                  {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                  {saving ? '保存中…' : '确认修改'}
                </Button>
              </div>
            </div>

                {isPermissionView ? (
                  !permissions ? (
                    <div className="py-10 text-center text-sm text-muted-foreground">
                      暂无权限配置
                    </div>
                  ) : activeTab.key === 'system' ? (
                    <div className="space-y-3 rounded-lg border border-border/60 p-4">
                      <h3 className="text-sm font-semibold">全局权限</h3>
                      <PermissionLayerEditor
                        layer={permissions.top}
                        onChange={(layer) => updatePermissionLayer(null, null, layer)}
                        disabled={saving}
                      />
                    </div>
                  ) : !permissions.sub_plugins[activeTab.key] ? (
                    <div className="py-10 text-center text-sm text-muted-foreground">
                      该插件暂无权限配置
                    </div>
                  ) : (
                    (() => {
                      const pluginPermission = permissions.sub_plugins[activeTab.key]
                      const keyword = search.trim().toLowerCase()
                      const commandEntries = Object.entries(pluginPermission.commands ?? {}).filter(
                        ([commandId, layer]) => {
                          if (!keyword) return true
                          const label = commandNames[activeTab.key]?.[commandId] || commandId
                          return (
                            label.toLowerCase().includes(keyword) ||
                            commandId.toLowerCase().includes(keyword) ||
                            String(layer.level || '').toLowerCase().includes(keyword)
                          )
                        },
                      )
                      return (
                        <div className="space-y-4">
                          <div className="space-y-3 rounded-lg border border-border/60 p-4">
                            <div className="flex flex-wrap items-center gap-2">
                              <h3 className="text-sm font-semibold">插件权限</h3>
                              <Badge variant="secondary">{levelLabel(pluginPermission.top.level)}</Badge>
                              <Badge variant="outline">
                                {pluginPermission.top.enabled !== false ? '已启用' : '已禁用'}
                              </Badge>
                              <Badge variant="outline">{sceneLabel(pluginPermission.top.scene)}</Badge>
                            </div>
                            <PermissionLayerEditor
                              layer={pluginPermission.top}
                              onChange={(layer) =>
                                updatePermissionLayer(activeTab.key, null, layer)
                              }
                              disabled={saving}
                            />
                          </div>

                          {commandEntries.length === 0 ? (
                            <div className="py-8 text-center text-sm text-muted-foreground">
                              没有匹配的命令权限
                            </div>
                          ) : (
                            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                              {commandEntries.map(([commandId, layer]) => {
                                const commandName =
                                  commandNames[activeTab.key]?.[commandId] || commandId
                                const whiteCount =
                                  (layer.whitelist?.users?.length ?? 0) +
                                  (layer.whitelist?.groups?.length ?? 0)
                                const blackCount =
                                  (layer.blacklist?.users?.length ?? 0) +
                                  (layer.blacklist?.groups?.length ?? 0)
                                return (
                                  <div
                                    key={commandId}
                                    className="space-y-3 rounded-lg border border-border/60 p-3"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <span className="truncate text-sm font-semibold">
                                        {commandName}
                                      </span>
                                      <div className="flex shrink-0 items-center gap-1.5">
                                        <Badge variant="outline" className="text-2xs">
                                          {levelLabel(layer.level)}
                                        </Badge>
                                        <label className="flex shrink-0 cursor-pointer items-center gap-2 text-sm">
                                          <Switch
                                            checked={layer.enabled !== false}
                                            disabled={saving}
                                            aria-label="启用该命令"
                                            onCheckedChange={(checked) =>
                                              updatePermissionLayer(activeTab.key, commandId, {
                                                ...layer,
                                                enabled: checked,
                                              })
                                            }
                                          />
                                          <span className="text-muted-foreground">启用</span>
                                        </label>
                                      </div>
                                    </div>
                                    <div className="flex flex-wrap items-center gap-1.5 text-2xs text-muted-foreground">
                                      <Badge variant="outline" className="text-2xs">
                                        {sceneLabel(layer.scene)}
                                      </Badge>
                                      <Badge variant="outline" className="text-2xs">
                                        白名单 {whiteCount}
                                      </Badge>
                                      <Badge variant="outline" className="text-2xs">
                                        黑名单 {blackCount}
                                      </Badge>
                                      {commandName !== commandId && (
                                        <span className="font-mono">{commandId}</span>
                                      )}
                                    </div>
                                    <PermissionLayerEditor
                                      layer={layer}
                                      onChange={(next) =>
                                        updatePermissionLayer(activeTab.key, commandId, next)
                                      }
                                      showEnabled={false}
                                      compact
                                      disabled={saving}
                                    />
                                  </div>
                                )
                              })}
                            </div>
                          )}
                        </div>
                      )
                    })()
                  )
                ) : cards.length === 0 ? (
                  <div className="py-10 text-center text-sm text-muted-foreground">该分类暂无可配置项</div>
                ) : activeCard && filteredSchemas.length > 0 ? (
                  <SchemaForm
                    schemas={filteredSchemas}
                    values={cardValues(activeCard)}
                    onChange={(next) => updateCard(activeCard, next)}
                    columns={activeTab.key === 'system' ? 4 : 3}
                  />
                ) : (
                  <div className="py-10 text-center text-sm text-muted-foreground">没有匹配的配置项</div>
                )}
          </CardContent>
        </Card>
      )}
      <UnsavedChangesGuard dirty={anyDirty} />
      <ConfirmDialog
        open={confirmReload}
        onOpenChange={setConfirmReload}
        title="重新加载配置？"
        description="当前未保存的草稿会被丢弃。"
        confirmLabel="丢弃并加载"
        onConfirm={() => { setConfirmReload(false); void loadAll() }}
      />
    </PinnedPage>
  )
}
