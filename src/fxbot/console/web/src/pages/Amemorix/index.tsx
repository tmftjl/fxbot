import { useEffect, useState, type ReactNode } from 'react'
import { RefreshCw } from 'lucide-react'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { tenantLabel } from '@/components/memory/format'
import { TenantSelect } from '@/components/memory/tenant-select'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { Button } from '@/components/ui/button'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { getApiErrorMessage } from '@/lib/api/client'
import { learningApi, type ChatTenant } from '@/lib/api/memory'
import { cn } from '@/lib/utils'
import { CorrectionsPanel } from './CorrectionsPanel'
import { ImagesPanel } from './ImagesPanel'
import { MemoryFlowPanel } from './MemoryFlowPanel'
import { QueryPanel } from './QueryPanel'
import { StatusPanel } from './StatusPanel'
import { TransferPanel } from './TransferPanel'

type TabKey = 'status' | 'query' | 'flow' | 'corrections' | 'transfer' | 'images'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'status', label: '状态与运行' },
  { key: 'query', label: '查询' },
  { key: 'flow', label: '记忆流' },
  { key: 'corrections', label: '回收与修正' },
  { key: 'transfer', label: '导入导出' },
  { key: 'images', label: '图片' },
]

const TAB_KEY = 'fxbot-amemorix-tab'
const TENANT_KEY = 'fxbot-amemorix-tenant'

function readStored(key: string): string {
  try {
    return window.localStorage.getItem(key) || ''
  } catch {
    return ''
  }
}

function writeStored(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // 忽略存储不可用
  }
}

function isTabKey(value: string): value is TabKey {
  return TABS.some((tab) => tab.key === value)
}

export default function AmemorixPage() {
  const [tenants, setTenants] = useState<ChatTenant[]>([])
  const [tenantsLoading, setTenantsLoading] = useState(true)
  const [tenantsError, setTenantsError] = useState<string | null>(null)
  const [tenant, setTenant] = useState(() => readStored(TENANT_KEY))
  const [tab, setTab] = useState<TabKey>(() => {
    const stored = readStored(TAB_KEY)
    return isTabKey(stored) ? stored : 'status'
  })
  const [refreshKey, setRefreshKey] = useState(0)
  const [refreshing, setRefreshing] = useState(false)

  const loadTenants = async (silent = false) => {
    if (!silent) setTenantsLoading(true)
    setTenantsError(null)
    try {
      const list = await learningApi.tenants()
      setTenants(list)
      setTenant((current) => {
        if (current && list.some((item) => item.tenant === current)) return current
        return list[0]?.tenant ?? ''
      })
    } catch (loadError) {
      setTenantsError(getApiErrorMessage(loadError, '加载聊天会话失败'))
    } finally {
      setTenantsLoading(false)
    }
  }

  useEffect(() => {
    void loadTenants()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    writeStored(TAB_KEY, tab)
  }, [tab])

  useEffect(() => {
    writeStored(TENANT_KEY, tenant)
  }, [tenant])

  const refresh = async () => {
    setRefreshing(true)
    try {
      await loadTenants(true)
      setRefreshKey((value) => value + 1)
    } finally {
      setRefreshing(false)
    }
  }

  const header = (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <h1 className="truncate text-2xl font-bold tracking-tight">长期记忆</h1>
        <div className="mt-1 text-sm text-muted-foreground">
          查询、记忆流、回收修正、导入导出与图片记忆；所有操作按会话隔离并走真实 A_Memorix 接口。
        </div>
      </div>
      <div className="header-action-row flex w-full flex-wrap items-center gap-2 sm:w-auto sm:justify-end">
        <Button variant="outline" onClick={() => void refresh()} disabled={refreshing || tenantsLoading}>
          <RefreshCw className={cn('h-4 w-4', (refreshing || tenantsLoading) && 'animate-spin')} />
          {refreshing ? '刷新中…' : '刷新'}
        </Button>
      </div>
    </div>
  )

  const toolbar = (
    <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
      <TenantSelect
        tenants={tenants}
        value={tenant}
        onChange={setTenant}
        loading={tenantsLoading}
        placeholder="选择记忆范围"
      />
      <TabButtonGroup
        value={tab}
        onValueChange={(value) => setTab(value as TabKey)}
        className="w-full sm:w-auto"
        options={TABS.map((item) => ({ value: item.key, label: item.label }))}
      />
    </div>
  )

  let content: ReactNode
  if (tenantsLoading && tenants.length === 0) {
    content = <LoadingBlock label="正在加载聊天会话…" rows={4} />
  } else if (tenantsError && tenants.length === 0) {
    content = <ErrorBlock message={tenantsError} onRetry={() => void loadTenants()} retrying={tenantsLoading} />
  } else if (!tenant && tab !== 'transfer') {
    content = (
      <EmptyBlock
        title={tenants.length === 0 ? '暂无会话记录' : '请选择会话'}
        description={
          tenants.length === 0
            ? '收到聊天消息后，这里会按会话展示长期记忆；导入导出仍可切换到「导入导出」标签使用。'
            : '从上方会话选择器中选择一个会话开始管理长期记忆。'
        }
      />
    )
  } else {
    const panelKey = `${tenant}:${refreshKey}`
    content = (
      <div className="space-y-3">
        {tenantsError && (
          <ErrorBlock message={tenantsError} onRetry={() => void loadTenants()} retrying={tenantsLoading} />
        )}
        <div className="text-xs text-muted-foreground">
          当前会话：<span className="font-mono">{tenantLabel(tenant)}</span>
        </div>
        {tab === 'status' && <StatusPanel key={panelKey} tenant={tenant} />}
        {tab === 'query' && <QueryPanel key={panelKey} tenant={tenant} />}
        {tab === 'flow' && <MemoryFlowPanel key={panelKey} tenant={tenant} />}
        {tab === 'corrections' && <CorrectionsPanel key={panelKey} tenant={tenant} />}
        {tab === 'transfer' && <TransferPanel key={panelKey} tenant={tenant} />}
        {tab === 'images' && <ImagesPanel key={panelKey} tenant={tenant} />}
      </div>
    )
  }

  return (
    <PinnedPage header={header} toolbar={toolbar}>
      {content}
    </PinnedPage>
  )
}
