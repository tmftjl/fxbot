import { useEffect, useState, type ReactNode } from 'react'
import { RefreshCw } from 'lucide-react'

import { EmptyBlock, LoadingBlock, ErrorBlock } from '@/components/memory/feedback'
import { TenantSelect } from '@/components/memory/tenant-select'
import { tenantLabel } from '@/components/memory/format'
import { Button } from '@/components/ui/button'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { getApiErrorMessage } from '@/lib/api/client'
import { learningApi, type ChatTenant } from '@/lib/api/memory'
import { cn } from '@/lib/utils'
import { EmojiPanel } from './EmojiPanel'
import { ExpressionPanel } from './ExpressionPanel'
import { JargonPanel } from './JargonPanel'
import { StylePanel } from './StylePanel'

type TabKey = 'style' | 'expression' | 'jargon' | 'emoji'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'style', label: '群风格' },
  { key: 'expression', label: '表达方式' },
  { key: 'jargon', label: '黑话' },
  { key: 'emoji', label: '表情包' },
]

const TAB_KEY = 'fxbot-learning-tab'
const TENANT_KEY = 'fxbot-learning-tenant'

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

export default function LearningPage() {
  const [tenants, setTenants] = useState<ChatTenant[]>([])
  const [tenantsLoading, setTenantsLoading] = useState(true)
  const [tenantsError, setTenantsError] = useState<string | null>(null)
  const [tenant, setTenant] = useState(() => readStored(TENANT_KEY))
  const [tab, setTab] = useState<TabKey>(() => {
    const stored = readStored(TAB_KEY)
    return isTabKey(stored) ? stored : 'style'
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
        <h1 className="truncate text-2xl font-bold tracking-tight">学习</h1>
        <div className="mt-1 text-sm text-muted-foreground">
          按会话隔离的群风格、表达、黑话与表情包；分页、筛选与搜索均走服务端。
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
  } else if (tenants.length === 0) {
    content = (
      <EmptyBlock
        title="暂无会话记录"
        description="收到聊天消息后，这里会按会话列出群风格、表达、黑话与表情包。"
      />
    )
  } else if (!tenant) {
    content = <EmptyBlock title="请选择会话" description="从上方会话选择器中选择一个会话开始管理学习资产。" />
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
        {tab === 'style' && <StylePanel key={panelKey} tenant={tenant} />}
        {tab === 'expression' && <ExpressionPanel key={panelKey} tenant={tenant} />}
        {tab === 'jargon' && <JargonPanel key={panelKey} tenant={tenant} />}
        {tab === 'emoji' && <EmojiPanel key={panelKey} tenant={tenant} />}
      </div>
    )
  }

  return (
    <PinnedPage header={header} toolbar={toolbar}>
      {content}
    </PinnedPage>
  )
}
