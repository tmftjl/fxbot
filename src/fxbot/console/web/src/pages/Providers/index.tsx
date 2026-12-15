import { useEffect, useMemo, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Cpu,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  aiProviderApi,
  type ModelRoutingData,
  type ProviderItem,
  type ProviderTypeOption,
  type VendorItem,
  type VendorTypeOption,
} from '@/lib/api/ai'
import { cn } from '@/lib/utils'
import { ModelDialog } from './ModelDialog'
import { RoutingPanel } from './RoutingPanel'
import { VendorDialog } from './VendorDialog'
import { WebServiceDialog } from './WebServiceDialog'

const PAGE_SIZE = 15

const CAPABILITY_LABELS: Record<string, string> = {
  chat: '对话',
  embedding: '嵌入',
  stt: '语音识别',
  tts: '语音合成',
}

const CAPABILITY_FILTERS = [
  { value: 'all', label: '全部' },
  { value: 'chat', label: '对话' },
  { value: 'embedding', label: '嵌入' },
  { value: 'stt', label: '语音识别' },
  { value: 'tts', label: '语音合成' },
] as const

type CapabilityFilter = (typeof CAPABILITY_FILTERS)[number]['value']

export default function ProvidersPage() {
  const [providers, setProviders] = useState<ProviderItem[]>([])
  const [vendors, setVendors] = useState<VendorItem[]>([])
  const [types, setTypes] = useState<ProviderTypeOption[]>([])
  const [vendorTypes, setVendorTypes] = useState<VendorTypeOption[]>([])
  const [defaultProvider, setDefaultProvider] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [routing, setRouting] = useState<ModelRoutingData | null>(null)
  const [routingLoading, setRoutingLoading] = useState(false)
  const [routingError, setRoutingError] = useState<string | null>(null)

  const [tab, setTab] = useState<'models' | 'routing'>('models')
  const [selectedVendor, setSelectedVendor] = useState('')
  const [capabilityFilter, setCapabilityFilter] = useState<CapabilityFilter>('all')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)

  const [vendorDialogOpen, setVendorDialogOpen] = useState(false)
  const [vendorEditing, setVendorEditing] = useState<VendorItem | null>(null)

  const [modelDialogOpen, setModelDialogOpen] = useState(false)
  const [modelEditing, setModelEditing] = useState<ProviderItem | null>(null)
  const [modelDefaultVendor, setModelDefaultVendor] = useState('')

  const [deleteModelTarget, setDeleteModelTarget] = useState<ProviderItem | null>(null)
  const [deletingModel, setDeletingModel] = useState(false)
  const [busyName, setBusyName] = useState('')

  const [deleteVendorTarget, setDeleteVendorTarget] = useState<VendorItem | null>(null)
  const [deletingVendor, setDeletingVendor] = useState(false)

  const [webDialogOpen, setWebDialogOpen] = useState(false)
  const [webServiceName, setWebServiceName] = useState<string | null>(null)

  const loadRouting = async (mode: 'initial' | 'refresh' = 'initial') => {
    if (mode === 'initial') setRoutingLoading(true)
    setRoutingError(null)
    try {
      setRouting(await aiProviderApi.routing())
    } catch (loadError) {
      const message = getApiErrorMessage(loadError, '加载任务路由失败')
      setRoutingError(message)
      if (mode === 'refresh') toast.error(message)
    } finally {
      setRoutingLoading(false)
    }
  }

  const loadProviders = async (mode: 'initial' | 'refresh' = 'initial') => {
    if (mode === 'initial') setLoading(true)
    else setRefreshing(true)
    setError(null)
    try {
      const data = await aiProviderApi.list()
      setProviders(data.providers)
      setVendors(data.vendors)
      setTypes(data.types)
      setVendorTypes(data.vendor_types)
      setDefaultProvider(data.default_provider)
      setSelectedVendor((current) =>
        current && data.vendors.some((item) => item.name === current) ? current : '',
      )
    } catch (loadError) {
      const message = getApiErrorMessage(loadError, '加载模型配置失败')
      setError(message)
      if (mode === 'refresh') toast.error(message)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }

  useEffect(() => {
    void loadProviders('initial')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (tab === 'routing' && !routing && !routingLoading) void loadRouting('initial')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, routing, routingLoading])

  useEffect(() => {
    setPage(1)
  }, [query, selectedVendor, capabilityFilter])

  const selectedVendorItem = useMemo(
    () => vendors.find((item) => item.name === selectedVendor) ?? null,
    [vendors, selectedVendor],
  )

  const visibleProviders = useMemo(() => {
    let list = providers
    if (selectedVendor) list = list.filter((item) => item.vendor === selectedVendor)
    if (capabilityFilter !== 'all') {
      list = list.filter((item) => item.provider_type === capabilityFilter)
    }
    const keyword = query.trim().toLowerCase()
    if (keyword) {
      list = list.filter((item) =>
        [
          item.name,
          item.model,
          item.type_label,
          item.type,
          item.provider_type,
          item.vendor,
        ].some((value) => String(value || '').toLowerCase().includes(keyword)),
      )
    }
    return list
  }, [providers, selectedVendor, capabilityFilter, query])

  const pageCount = Math.max(1, Math.ceil(visibleProviders.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount)
  const pageItems = visibleProviders.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

  const refreshAll = async () => {
    await loadProviders('refresh')
    if (routing) await loadRouting('refresh')
  }

  const openVendor = (vendor: VendorItem | null) => {
    setVendorEditing(vendor)
    setVendorDialogOpen(true)
  }

  const openModel = (model: ProviderItem | null, vendorName?: string) => {
    setModelEditing(model)
    setModelDefaultVendor(model?.vendor ?? vendorName ?? selectedVendor ?? '')
    setModelDialogOpen(true)
  }

  const makeDefault = async (item: ProviderItem) => {
    if (busyName) return
    setBusyName(item.name)
    try {
      await aiProviderApi.setDefault(item.name)
      toast.success(`已将「${item.name}」设为默认模型`)
      await loadProviders('refresh')
      if (routing) await loadRouting('refresh')
    } catch (actionError) {
      toast.error(getApiErrorMessage(actionError, '设置默认模型失败'))
    } finally {
      setBusyName('')
    }
  }

  const removeModel = async () => {
    if (!deleteModelTarget) return
    setDeletingModel(true)
    try {
      await aiProviderApi.removeModel(deleteModelTarget.name)
      toast.success(`已删除模型「${deleteModelTarget.name}」`)
      setDeleteModelTarget(null)
      await loadProviders('refresh')
      if (routing) await loadRouting('refresh')
    } catch (actionError) {
      toast.error(getApiErrorMessage(actionError, '删除模型失败'))
    } finally {
      setDeletingModel(false)
    }
  }

  const removeVendor = async () => {
    if (!deleteVendorTarget) return
    setDeletingVendor(true)
    try {
      const name = deleteVendorTarget.name
      await aiProviderApi.removeVendor(name)
      toast.success(`已删除厂商「${name}」${deleteVendorTarget.model_count ? '及其模型' : ''}`)
      setDeleteVendorTarget(null)
      if (selectedVendor === name) setSelectedVendor('')
      await loadProviders('refresh')
      if (routing) await loadRouting('refresh')
    } catch (actionError) {
      toast.error(getApiErrorMessage(actionError, '删除厂商失败'))
    } finally {
      setDeletingVendor(false)
    }
  }

  const openWebService = (name: string | null) => {
    setWebServiceName(name)
    setWebDialogOpen(true)
  }

  const header = (
    <AiPageHeader
      title="模型配置"
      subtitle={`共 ${vendors.length} 个厂商 · ${providers.length} 个模型 · 默认对话：${defaultProvider || '未设置'}`}
      actions={
        <Button variant="outline" onClick={() => void refreshAll()} disabled={refreshing}>
          <RefreshCw className={cn('h-4 w-4', refreshing && 'animate-spin')} />
          {refreshing ? '刷新中…' : '刷新'}
        </Button>
      }
    />
  )

  const toolbar = (
    <TabButtonGroup
      value={tab}
      onValueChange={(value) => setTab(value as 'models' | 'routing')}
      className="grid w-full grid-cols-2 sm:w-[220px] [&>button]:gap-1.5 [&>button]:px-3"
      options={[
        { value: 'models', label: '模型设置', icon: <Cpu className="h-4 w-4" /> },
        { value: 'routing', label: '功能分配', icon: <SlidersHorizontal className="h-4 w-4" /> },
      ]}
    />
  )

  return (
    <PinnedPage header={header} toolbar={toolbar}>
      {tab === 'models' ? (
        loading ? (
          <LoadingBlock label="正在加载模型配置…" rows={4} />
        ) : error ? (
          <ErrorBlock message={error} onRetry={() => void loadProviders('initial')} retrying={loading} />
        ) : (
          <div className="grid items-start gap-4 lg:grid-cols-[220px_minmax(0,1fr)]">
            <Card className="h-fit overflow-hidden">
              <CardContent className="p-0 py-2 sm:p-0 sm:py-2">
                <div className="flex flex-col">
                  <button
                    type="button"
                    onClick={() => setSelectedVendor('')}
                    aria-pressed={!selectedVendor}
                    className={cn(
                      'flex w-full flex-col items-start gap-0.5 px-4 py-2.5 text-left transition-colors',
                      !selectedVendor ? 'bg-primary/10 text-primary' : 'hover:bg-muted/40',
                    )}
                  >
                    <span className="w-full truncate text-sm font-medium">全部厂商</span>
                    <span className="w-full truncate text-2xs text-muted-foreground">
                      {providers.length > 0 ? `${providers.length} 个模型` : '还没有添加模型厂商'}
                    </span>
                  </button>
                  {vendors.map((vendor) => {
                    const active = selectedVendor === vendor.name
                    return (
                      <button
                        key={vendor.name}
                        type="button"
                        title={`${vendor.name} · ${vendor.base_url}`}
                        aria-pressed={active}
                        onClick={() => setSelectedVendor(vendor.name)}
                        className={cn(
                          'flex w-full flex-col items-start gap-0.5 px-4 py-2.5 text-left transition-colors',
                          active ? 'bg-primary/10 text-primary' : 'hover:bg-muted/40',
                        )}
                      >
                        <span className="flex w-full items-center gap-2">
                          <span
                            className={cn(
                              'h-2 w-2 shrink-0 rounded-full',
                              vendor.has_api_key ? 'bg-emerald-500' : 'bg-muted-foreground/30',
                            )}
                            aria-hidden="true"
                          />
                          <span className="truncate text-sm font-medium">{vendor.name}</span>
                        </span>
                        <span className="w-full truncate pl-4 text-2xs text-muted-foreground">
                          {vendor.model_count} 个模型 · {vendor.base_url}
                        </span>
                      </button>
                    )
                  })}
                </div>
                <div className="px-2 pt-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="w-full justify-start gap-2 text-muted-foreground hover:text-foreground"
                    disabled={vendorTypes.length === 0}
                    onClick={() => openVendor(null)}
                  >
                    <Plus className="h-4 w-4" />
                    添加厂商
                  </Button>
                </div>
              </CardContent>
            </Card>
            <Card className="min-w-0">
              <CardContent className="space-y-3 p-4 sm:p-6">
                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <b className="font-mono text-xs font-normal tracking-[0.16em]">MODELS</b>
                    <h2 className="text-base font-semibold">模型列表</h2>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {CAPABILITY_FILTERS.map((item) => (
                      <button
                        key={item.value}
                        type="button"
                        onClick={() => setCapabilityFilter(item.value)}
                        className={cn(
                          'rounded-full border px-2.5 py-1 text-xs transition-colors',
                          capabilityFilter === item.value
                            ? 'border-primary/30 bg-primary/10 font-medium text-primary'
                            : 'border-border/60 text-muted-foreground hover:bg-muted/50 hover:text-foreground',
                        )}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                  <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2">
                    <span className="text-xs tabular-nums text-muted-foreground">
                      {visibleProviders.length} 个模型
                    </span>
                    <div className="relative w-full sm:w-56">
                      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                      <Input
                        value={query}
                        onChange={(event) => setQuery(event.target.value)}
                        placeholder="搜索名称、模型或厂商"
                        className="h-9 pl-8"
                      />
                    </div>
                    <Button
                      size="sm"
                      className="h-9 shrink-0"
                      onClick={() => openModel(null)}
                      disabled={vendors.length === 0}
                    >
                      <Plus className="h-4 w-4" />
                      添加模型
                    </Button>
                  </div>
                </div>

                {selectedVendorItem && (
                  <div className="rounded-lg border border-border/60 px-4 py-3">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                          <h3 className="text-sm font-semibold">{selectedVendorItem.name}</h3>
                          <span className="text-xs text-muted-foreground">
                            {selectedVendorItem.model_count} 个模型
                          </span>
                          <span className="text-xs text-muted-foreground">
                            {selectedVendorItem.type_label}
                          </span>
                          <span
                            className={cn(
                              'text-xs',
                              selectedVendorItem.has_api_key
                                ? 'text-emerald-600 dark:text-emerald-400'
                                : 'text-destructive',
                            )}
                          >
                            {selectedVendorItem.has_api_key ? '密钥已配置' : '密钥未配置'}
                          </span>
                        </div>
                        <p
                          className="mt-1 truncate text-xs text-muted-foreground"
                          title={selectedVendorItem.base_url}
                        >
                          {selectedVendorItem.base_url}
                        </p>
                      </div>
                      <div className="flex shrink-0 gap-1">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-9"
                          onClick={() => openVendor(selectedVendorItem)}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                          编辑厂商
                        </Button>
                        <Button
                          type="button"
                          variant="destructive"
                          size="icon"
                          className="h-9 w-9"
                          title="删除厂商"
                          aria-label={`删除厂商 ${selectedVendorItem.name}`}
                          onClick={() => setDeleteVendorTarget(selectedVendorItem)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  </div>
                )}

                {visibleProviders.length === 0 ? (
                  <EmptyBlock
                    title={
                      vendors.length === 0
                        ? '还没有模型厂商'
                        : providers.length === 0
                          ? '还没有模型'
                          : '没有匹配的模型'
                    }
                    description={
                      vendors.length === 0
                        ? '先添加一个模型厂商，再给厂商添加模型。'
                        : providers.length === 0
                          ? '为厂商添加第一个模型，AI 对话才能工作。'
                          : '调整能力筛选、厂商筛选或搜索关键字。'
                    }
                    icon={<Cpu className="h-8 w-8" />}
                    action={
                      vendors.length === 0 ? (
                        vendorTypes.length > 0 ? (
                          <Button onClick={() => openVendor(null)}>
                            <Plus className="h-4 w-4" />
                            添加第一个厂商
                          </Button>
                        ) : undefined
                      ) : providers.length === 0 ? (
                        <Button onClick={() => openModel(null)}>
                          <Plus className="h-4 w-4" />
                          添加第一个模型
                        </Button>
                      ) : undefined
                    }
                  />
                ) : (
                  <>
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead className="min-w-[180px]">模型</TableHead>
                          <TableHead className="min-w-[110px]">厂商</TableHead>
                          <TableHead className="whitespace-nowrap">能力</TableHead>
                          <TableHead className="whitespace-nowrap">超时</TableHead>
                          <TableHead className="whitespace-nowrap">密钥</TableHead>
                          <TableHead className="whitespace-nowrap">默认</TableHead>
                          <TableHead className="whitespace-nowrap text-right">操作</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {pageItems.map((item) => (
                          <TableRow key={item.name}>
                            <TableCell>
                              <div className="font-medium">{item.name}</div>
                              <div className="mt-0.5 truncate font-mono text-xs text-muted-foreground">
                                {item.model}
                              </div>
                            </TableCell>
                            <TableCell className="text-sm">
                              <div>{item.vendor || '—'}</div>
                              <div className="mt-0.5 text-xs text-muted-foreground">
                                {item.type_label}
                              </div>
                            </TableCell>
                            <TableCell>
                              <Badge
                                variant={item.provider_type === 'chat' ? 'default' : 'secondary'}
                              >
                                {CAPABILITY_LABELS[item.provider_type] ?? item.provider_type}
                              </Badge>
                            </TableCell>
                            <TableCell className="whitespace-nowrap text-sm tabular-nums">
                              {item.timeout}s
                            </TableCell>
                            <TableCell className="whitespace-nowrap">
                              <span
                                className={
                                  item.has_api_key ? 'text-sm' : 'text-sm text-destructive'
                                }
                              >
                                {item.has_api_key ? '已配置' : '未配置'}
                              </span>
                            </TableCell>
                            <TableCell className="whitespace-nowrap">
                              {item.is_default ? (
                                <span className="text-sm text-primary">当前默认</span>
                              ) : item.provider_type === 'chat' ? (
                                <Button
                                  variant="link"
                                  size="sm"
                                  className="h-auto px-0"
                                  disabled={busyName === item.name}
                                  onClick={() => void makeDefault(item)}
                                >
                                  {busyName === item.name ? '设置中…' : '设为默认'}
                                </Button>
                              ) : (
                                <span className="text-xs text-muted-foreground">—</span>
                              )}
                            </TableCell>
                            <TableCell className="whitespace-nowrap">
                              <div className="flex justify-end gap-1">
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => openModel(item)}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                  编辑
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  className="text-destructive hover:text-destructive"
                                  onClick={() => setDeleteModelTarget(item)}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                  删除
                                </Button>
                              </div>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>

                    {pageCount > 1 && (
                      <div className="flex items-center justify-end gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={currentPage <= 1}
                          onClick={() => setPage((prev) => Math.max(1, prev - 1))}
                        >
                          <ChevronLeft className="h-4 w-4" />
                          上一页
                        </Button>
                        <span className="text-xs text-muted-foreground">
                          {currentPage} / {pageCount}
                        </span>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={currentPage >= pageCount}
                          onClick={() => setPage((prev) => Math.min(pageCount, prev + 1))}
                        >
                          下一页
                          <ChevronRight className="h-4 w-4" />
                        </Button>
                      </div>
                    )}
                  </>
                )}
              </CardContent>
            </Card>
          </div>
        )
      ) : (
        <RoutingPanel
          routing={routing}
          providers={providers}
          loading={routingLoading}
          error={routingError}
          onRefresh={() => loadRouting('refresh')}
          onAddWebService={() => openWebService(null)}
          onEditWebService={(name) => openWebService(name)}
        />
      )}

      {vendorDialogOpen && (
        <VendorDialog
          key={vendorEditing?.name ?? 'new-vendor'}
          open
          editing={vendorEditing}
          vendorTypes={vendorTypes}
          onOpenChange={(next) => {
            if (!next) setVendorDialogOpen(false)
          }}
          onSaved={async () => {
            await loadProviders('refresh')
            if (routing) await loadRouting('refresh')
          }}
        />
      )}

      {modelDialogOpen && (
        <ModelDialog
          key={modelEditing?.name ?? 'new-model'}
          open
          editing={modelEditing}
          vendors={vendors}
          types={types}
          defaultVendor={modelDefaultVendor}
          onOpenChange={(next) => {
            if (!next) setModelDialogOpen(false)
          }}
          onSaved={async () => {
            await loadProviders('refresh')
            if (routing) await loadRouting('refresh')
          }}
        />
      )}

      {webDialogOpen && (
        <WebServiceDialog
          key={webServiceName ?? 'new-web-service'}
          open
          serviceName={webServiceName}
          onOpenChange={(next) => {
            if (!next) setWebDialogOpen(false)
          }}
          onSaved={async () => {
            await loadRouting('refresh')
          }}
        />
      )}

      <ConfirmDialog
        open={Boolean(deleteModelTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteModelTarget(null)
        }}
        title="删除模型"
        description={`确认删除模型「${deleteModelTarget?.name ?? ''}」？${
          deleteModelTarget?.is_default ? '删除后会自动切换到其他对话模型。' : ''
        }`}
        confirmLabel="删除"
        destructive
        loading={deletingModel}
        onConfirm={() => void removeModel()}
      />

      <ConfirmDialog
        open={Boolean(deleteVendorTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteVendorTarget(null)
        }}
        title="删除厂商"
        description={`确认删除厂商「${deleteVendorTarget?.name ?? ''}」？${
          deleteVendorTarget?.model_count
            ? `它下面的 ${deleteVendorTarget.model_count} 个模型也会一起删除。`
            : ''
        }`}
        confirmLabel="删除"
        destructive
        loading={deletingVendor}
        onConfirm={() => void removeVendor()}
      />
    </PinnedPage>
  )
}
