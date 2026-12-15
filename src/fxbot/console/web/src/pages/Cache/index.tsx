import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Database, RefreshCw, Trash2 } from 'lucide-react'
import { toast } from 'sonner'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { PinnedPage, headerActionRowClass } from '@/components/layout/PinnedPage'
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
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { getApiErrorMessage } from '@/lib/api/client'
import {
  cacheApi,
  type CacheClearPayload,
  type CacheKeys,
  type CacheStats,
} from '@/lib/api/stats'
import { MetricCard } from '@/components/stats/MetricCard'
import { SectionCard } from '@/components/stats/SectionCard'
import {
  formatBytes,
  formatDateTime,
  formatMetric,
  formatPercent,
  formatTtl,
} from '@/components/stats/format'
import { useAsyncResource } from '@/components/stats/useAsyncResource'

const KEYS_LIMIT = 200

interface KeysState {
  data: CacheKeys | null
  loading: boolean
  error: unknown
}

function clearTargetLabel(target: CacheClearPayload | null): string {
  if (!target) return ''
  if (target.scope === 'all') return '全部缓存'
  if (target.scope === 'domain') return `缓存域「${target.domain}」`
  return `缓存键「${target.key}」`
}

export default function CachePage() {
  const stats = useAsyncResource((signal) => cacheApi.stats({ signal }), [])
  const [selectedDomain, setSelectedDomain] = useState('')
  const [keysOpen, setKeysOpen] = useState(false)
  const [keys, setKeys] = useState<KeysState>({ data: null, loading: false, error: null })
  const [clearTarget, setClearTarget] = useState<CacheClearPayload | null>(null)
  const [clearing, setClearing] = useState(false)

  const keysAbort = useRef<AbortController | null>(null)
  const keysSeq = useRef(0)

  const loadKeys = useCallback(async (domain: string) => {
    keysAbort.current?.abort()
    const controller = new AbortController()
    keysAbort.current = controller
    const seq = ++keysSeq.current
    setKeys({ data: null, loading: true, error: null })
    try {
      const data = await cacheApi.keys(domain, KEYS_LIMIT, { signal: controller.signal })
      if (controller.signal.aborted || seq !== keysSeq.current) return
      setKeys({ data, loading: false, error: null })
    } catch (error) {
      if (controller.signal.aborted || seq !== keysSeq.current) return
      setKeys({ data: null, loading: false, error })
    }
  }, [])

  useEffect(
    () => () => {
      keysAbort.current?.abort()
    },
    [],
  )

  const statsData: CacheStats | null = stats.data
  const domains = statsData?.domains ?? []

  const overallHitRate = useMemo(() => {
    if (!statsData || statsData.domains.length === 0) return null
    const hits = statsData.domains.reduce((total, domain) => total + domain.hits, 0)
    const misses = statsData.domains.reduce((total, domain) => total + domain.misses, 0)
    if (hits + misses === 0) return null
    return hits / (hits + misses)
  }, [statsData])

  function openKeys(domain: string) {
    setSelectedDomain(domain)
    setKeysOpen(true)
    void loadKeys(domain)
  }

  function refreshAll() {
    stats.reload()
    if (keysOpen && selectedDomain) void loadKeys(selectedDomain)
  }

  async function confirmClear() {
    const target = clearTarget
    if (!target || clearing) return
    setClearing(true)
    try {
      const result = await cacheApi.clear(target)
      const label = clearTargetLabel(target)
      toast.success(
        result.removed == null
          ? `${label}已清空`
          : `${label}已清空，移除 ${result.removed} 个条目`,
      )
      stats.reload()
      if (target.scope === 'all') {
        setKeysOpen(false)
        setKeys({ data: null, loading: false, error: null })
      } else if (keysOpen && selectedDomain) {
        void loadKeys(selectedDomain)
      }
      setClearTarget(null)
    } catch (error) {
      toast.error(getApiErrorMessage(error, '清空缓存失败，请刷新后重试'))
    } finally {
      setClearing(false)
    }
  }

  const header = (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold tracking-tight">缓存</h1>
        <p className="text-sm text-muted-foreground">
          进程内存、缓存域与键列表。没有可测量指标时显示“未知”，不会用 0 冒充；清理前需要二次确认。
        </p>
      </div>
      <div className={headerActionRowClass}>
        <Button type="button" variant="outline" onClick={refreshAll} disabled={stats.loading || clearing}>
          <RefreshCw className={stats.loading ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
          刷新
        </Button>
        <Button
          type="button"
          variant="destructive"
          disabled={stats.loading || clearing}
          onClick={() => setClearTarget({ scope: 'all' })}
        >
          <Trash2 className="h-4 w-4" />
          清空全部
        </Button>
      </div>
    </div>
  )

  const clearLabel = clearTargetLabel(clearTarget)

  return (
    <PinnedPage header={header}>
      <SectionCard
        title="进程与缓存总量"
        description="RSS 由 psutil 读取，不可用时显示未知；缓存字节与条目数来自进程内缓存快照。"
      >
        {stats.loading ? (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {Array.from({ length: 4 }).map((_, index) => (
              <MetricCard key={index} label="加载中" value="" loading />
            ))}
          </div>
        ) : stats.error != null ? (
          <ErrorBlock
            title="缓存统计加载失败"
            message={getApiErrorMessage(stats.error, '请确认后端服务可用后重试')}
            onRetry={stats.reload}
          />
        ) : statsData ? (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="进程 RSS"
              value={formatBytes(statsData.process.rss)}
              hint="当前 FxBot 进程常驻内存"
              source="缓存接口 /cache"
              caliber="psutil 读取；不可用时为未知"
            />
            <MetricCard
              label="缓存占用"
              value={formatBytes(statsData.process.cache_bytes)}
              hint="所有缓存域字节合计"
              source="缓存接口 /cache"
              caliber="按键和值估算大小"
            />
            <MetricCard
              label="缓存条目"
              value={formatMetric(statsData.process.entries)}
              hint={`${domains.length} 个缓存域`}
              source="缓存接口 /cache"
              caliber="当前有效条目数"
            />
            <MetricCard
              label="总体命中率"
              value={overallHitRate == null ? '未知' : formatPercent(overallHitRate)}
              hint={
                overallHitRate == null
                  ? '尚未发生命中/未命中访问'
                  : '命中数 / (命中数 + 未命中数)'
              }
              source="缓存接口 /cache"
              caliber="无访问记录时显示未知"
            />
          </div>
        ) : null}
      </SectionCard>

      <SectionCard
        title="缓存域明细"
        description="按占用降序排列。命中率在没有命中/未命中记录时显示未知；TTL 为剩余时间，null 表示永久。"
        actions={
          statsData ? (
            <Badge variant="secondary">{domains.length} 个缓存域</Badge>
          ) : null
        }
      >
        {stats.loading ? (
          <LoadingBlock label="正在加载缓存域…" rows={3} />
        ) : stats.error != null ? (
          <ErrorBlock
            title="缓存域加载失败"
            message={getApiErrorMessage(stats.error, '请确认后端服务可用后重试')}
            onRetry={stats.reload}
          />
        ) : domains.length === 0 ? (
          <EmptyBlock
            title="暂无缓存域"
            description="当前进程还没有写入任何缓存记录。"
            icon={<Database className="h-8 w-8" />}
          />
        ) : (
          <div className="overflow-x-auto rounded-md border border-border/60">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>缓存域</TableHead>
                  <TableHead className="text-right">条目</TableHead>
                  <TableHead className="text-right">占用</TableHead>
                  <TableHead className="text-right">命中率</TableHead>
                  <TableHead className="text-right">命中 / 未命中</TableHead>
                  <TableHead className="text-right">淘汰 / 过期</TableHead>
                  <TableHead className="text-right">写入次数</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {domains.map((domain) => {
                  const accesses = domain.hits + domain.misses
                  return (
                    <TableRow key={domain.domain}>
                      <TableCell className="max-w-[18rem] truncate font-mono text-xs" title={domain.domain}>
                        {domain.domain}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatMetric(domain.entries)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatBytes(domain.bytes)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {accesses === 0 ? (
                          <span className="text-muted-foreground">未知</span>
                        ) : (
                          formatPercent(domain.hit_rate)
                        )}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatMetric(domain.hits)} / {formatMetric(domain.misses)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatMetric(domain.evictions)} / {formatMetric(domain.expired)}
                      </TableCell>
                      <TableCell className="text-right text-xs tabular-nums">
                        {formatMetric(domain.sets)}
                      </TableCell>
                      <TableCell>
                        <div className="flex justify-end gap-1">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={clearing}
                            onClick={() => openKeys(domain.domain)}
                          >
                            查看键
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="text-destructive hover:text-destructive"
                            disabled={clearing}
                            onClick={() => setClearTarget({ scope: 'domain', domain: domain.domain })}
                          >
                            清空该域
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
      </SectionCard>

      <Dialog open={keysOpen} onOpenChange={setKeysOpen}>
        <DialogContent className="max-w-5xl">
          <DialogHeader>
            <DialogTitle>缓存键 · {selectedDomain || '未知缓存域'}</DialogTitle>
            <DialogDescription>
              按占用降序展示前 {KEYS_LIMIT} 个键；
              TTL 为剩余时间，null 表示永久。
            </DialogDescription>
          </DialogHeader>

          {keys.loading ? (
            <LoadingBlock label="正在加载缓存键…" rows={4} />
          ) : keys.error != null ? (
            <ErrorBlock
              title="缓存键加载失败"
              message={getApiErrorMessage(keys.error, '请刷新缓存键列表后重试')}
              onRetry={() => selectedDomain && void loadKeys(selectedDomain)}
              retrying={keys.loading}
            />
          ) : !keys.data || keys.data.keys.length === 0 ? (
            <EmptyBlock
              title="该缓存域暂无键"
              description="缓存域可能已被清空，或当前没有仍有效的条目。"
            />
          ) : (
            <div className="space-y-3">
              <p className="text-xs text-muted-foreground">
                共 {formatMetric(keys.data.total)} 个键，当前显示 {keys.data.keys.length} 个（最多 {KEYS_LIMIT} 个）
              </p>
              <div className="max-h-[55vh] overflow-auto rounded-md border border-border/60">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>键名</TableHead>
                      <TableHead className="text-right">占用</TableHead>
                      <TableHead>TTL</TableHead>
                      <TableHead>创建时间</TableHead>
                      <TableHead>最后访问</TableHead>
                      <TableHead className="text-right">操作</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {keys.data.keys.map((item) => (
                      <TableRow key={item.key}>
                        <TableCell className="max-w-[22rem] truncate font-mono text-xs" title={item.key}>
                          {item.key}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-right text-xs tabular-nums">
                          {formatBytes(item.bytes)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-xs">{formatTtl(item.ttl)}</TableCell>
                        <TableCell className="whitespace-nowrap text-xs">
                          {formatDateTime(item.created_at)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-xs">
                          {formatDateTime(item.accessed_at)}
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="text-destructive hover:text-destructive"
                            disabled={clearing}
                            onClick={() => setClearTarget({ scope: 'key', key: item.key })}
                          >
                            清空此键
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </div>
          )}

          <div className="flex justify-end">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={keys.loading || !selectedDomain}
              onClick={() => selectedDomain && void loadKeys(selectedDomain)}
            >
              <RefreshCw className={keys.loading ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />
              刷新键列表
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={clearTarget != null}
        onOpenChange={(open) => {
          if (!open && !clearing) setClearTarget(null)
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>清空缓存</AlertDialogTitle>
            <AlertDialogDescription>
              确定清空{clearLabel}？此操作不可撤销，清理完成后会重新读取缓存统计。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={clearing}>取消</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={clearing}
              onClick={(event) => {
                event.preventDefault()
                void confirmClear()
              }}
            >
              {clearing ? '清理中…' : '确定清空'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PinnedPage>
  )
}
