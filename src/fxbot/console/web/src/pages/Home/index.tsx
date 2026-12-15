import { Link } from 'react-router-dom'
import {
  ArrowUpRight,
  BarChart3,
  Bot,
  Brain,
  Cpu,
  Database,
  Github,
  HardDrive,
  RefreshCw,
  ScrollText,
  Settings2,
  Users,
} from 'lucide-react'

import { ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { pageStackClass } from '@/components/layout/PinnedPage'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/contexts/AuthContext'
import { botsApi, systemApi } from '@/lib/api/stats'
import { getApiErrorMessage } from '@/lib/api/client'
import { formatBytes, formatSpeed, formatUptime } from '@/components/stats/format'
import { SectionCard } from '@/components/stats/SectionCard'
import { useAsyncResource } from '@/components/stats/useAsyncResource'
import { cn } from '@/lib/utils'

const QUICK_LINKS = [
  { href: '/stats', label: '数据看板', description: '查看关键数据与趋势', icon: BarChart3 },
  { href: '/botops', label: 'Bot 操作台', description: '会话、发送与群管理', icon: Bot },
  { href: '/config', label: '插件配置', description: '管理插件与系统配置', icon: Settings2 },
  { href: '/logs', label: '运行日志', description: '查看实时与历史日志', icon: ScrollText },
  { href: '/database', label: '数据库管理', description: '浏览和管理数据表', icon: Database },
  { href: '/providers', label: '模型配置', description: 'Provider 与路由设置', icon: Cpu },
  { href: '/personas', label: '人格管理', description: '人格与知识库', icon: Brain },
  { href: '/membership', label: '会员续费', description: '会员群与续费管理', icon: Users },
  { href: '/cache', label: '缓存', description: '查看和清理缓存', icon: HardDrive },
] as const

function greetingText(hour: number): string {
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  if (hour < 20) return '傍晚好'
  return '晚上好'
}

function sparkPath(values: number[] | undefined, height = 24): string {
  if (!values || values.length < 2) return ''
  return values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * 100
      const y = height - (Math.min(Math.max(value, 0), 100) / 100) * height
      return `${index === 0 ? 'M' : 'L'}${x.toFixed(2)},${y.toFixed(2)}`
    })
    .join(' ')
}

function gaugeTone(percent: number | null | undefined): string {
  if (percent == null) return 'bg-muted-foreground/40'
  if (percent >= 90) return 'bg-destructive'
  if (percent >= 75) return 'bg-amber-500'
  return 'bg-emerald-500'
}

function GaugeRow({
  label,
  percent,
  detail,
  history,
  sparkClass,
}: {
  label: string
  percent: number | null | undefined
  detail: string
  history?: number[]
  sparkClass?: string
}) {
  const clamped = Math.max(0, Math.min(100, percent ?? 0))
  return (
    <div className="min-w-0 space-y-1.5">
      <div className="flex items-center gap-2.5">
        <span className="shrink-0 text-sm font-medium">{label}</span>
        {history && history.length >= 2 ? (
          <svg
            className={cn('h-6 min-w-0 flex-1', sparkClass)}
            viewBox="0 0 100 24"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <path
              d={sparkPath(history)}
              fill="none"
              stroke="currentColor"
              strokeWidth={1.5}
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        ) : (
          <span className="flex-1" />
        )}
        <span className="shrink-0 text-base font-semibold tabular-nums">
          {percent == null ? '未知' : `${percent}%`}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div
          className={cn('h-full rounded-full transition-all', gaugeTone(percent))}
          style={{ width: `${clamped}%` }}
        />
      </div>
      <div className="truncate text-xs text-muted-foreground" title={detail}>
        {detail}
      </div>
    </div>
  )
}

export default function HomePage() {
  const { profile } = useAuth()
  const bots = useAsyncResource((signal) => botsApi.list({ signal }), [])
  const system = useAsyncResource((signal) => systemApi.status({ signal }), [])

  const now = new Date()
  const greeting = greetingText(now.getHours())
  const dateText = now.toLocaleDateString('zh-CN', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  })
  const displayName = profile?.username || 'root'
  const systemData = system.data
  const systemInfo = systemData?.system
  const onlineBots = bots.data?.bots ?? []
  const diskTotals = (systemData?.disks ?? []).reduce(
    (acc, disk) => ({
      used: acc.used + (disk.used || 0),
      total: acc.total + (disk.total || 0),
    }),
    { used: 0, total: 0 },
  )
  const diskPercent =
    diskTotals.total > 0
      ? Math.round((diskTotals.used / diskTotals.total) * 1000) / 10
      : null
  const refreshing = bots.loading || system.loading
  const refresh = () => {
    bots.reload()
    system.reload()
  }

  return (
    <div className={cn('flex flex-col', pageStackClass)}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">{dateText}</p>
          <h1 className="text-2xl font-bold tracking-tight">
            {greeting}，{displayName}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">欢迎回到 FxBot 管理控制台</p>
        </div>
        <a
          href="https://github.com/tmftjl/fxbot"
          target="_blank"
          rel="noopener noreferrer"
          title="打开 GitHub 仓库"
          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border/70 bg-background px-3 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          <Github className="h-3.5 w-3.5" />
          GitHub
          <ArrowUpRight className="h-3.5 w-3.5" />
        </a>
      </div>

      <SectionCard
        title={
          <span className="flex items-center gap-2">
            <Bot className="h-4 w-4 text-primary" />
            Bot 连接状态
            <Badge variant="secondary" className="font-normal">
              {onlineBots.length} 个在线
            </Badge>
          </span>
        }
        actions={
          <Button type="button" variant="outline" size="sm" onClick={refresh} disabled={refreshing}>
            <RefreshCw className={refreshing ? 'h-3.5 w-3.5 animate-spin' : 'h-3.5 w-3.5'} />
            刷新
          </Button>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {[
              ['操作系统', systemInfo ? `${systemInfo.platform} ${systemInfo.release}` : '未知'],
              ['Python 版本', systemInfo?.python ?? '未知'],
              ['架构', systemInfo?.machine ?? '未知'],
              ['进程运行时间', systemData?.process ? formatUptime(systemData.process.uptime) : '未知'],
            ].map(([label, value]) => (
              <div key={label}>
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="mt-1 text-lg font-semibold tracking-tight">{value}</p>
              </div>
            ))}
          </div>

          {bots.loading ? (
            <LoadingBlock label="正在读取在线 Bot…" rows={2} />
          ) : bots.error != null ? (
            <ErrorBlock
              title="在线 Bot 加载失败"
              message={getApiErrorMessage(bots.error, '请确认后端服务可用后重试')}
              onRetry={bots.reload}
            />
          ) : onlineBots.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border/60 px-3 py-5 text-center text-sm text-muted-foreground">
              当前没有在线 Bot
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {onlineBots.map((bot) => (
                <div
                  key={`${bot.adapter}:${bot.self_id}`}
                  title="已连接"
                  className="inline-flex w-fit items-center gap-1.5 rounded-full border border-primary/25 bg-primary/[0.04] px-2.5 py-1 font-mono text-sm leading-none"
                >
                  <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
                  <span className="whitespace-nowrap">{bot.adapter}:{bot.self_id}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </SectionCard>

      <div className="grid gap-3 xl:grid-cols-2">
        <SectionCard title="快捷导航">
          <div className="grid gap-2 sm:grid-cols-2">
            {QUICK_LINKS.map((item) => {
              const Icon = item.icon
              return (
                <Link
                  key={item.href}
                  to={item.href}
                  className="group flex items-center gap-3 rounded-lg border border-border/60 p-3 transition-colors hover:bg-accent/60"
                >
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <Icon className="h-4 w-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium">{item.label}</span>
                    <span className="block truncate text-xs text-muted-foreground">
                      {item.description}
                    </span>
                  </span>
                  <ArrowUpRight className="h-3.5 w-3.5 text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
                </Link>
              )
            })}
          </div>
        </SectionCard>

        <SectionCard
          title="系统信息"
          description={systemInfo ? `${systemInfo.platform} ${systemInfo.release}` : undefined}
          className="flex h-full flex-col"
          contentClassName="flex flex-1 flex-col p-4 pt-0 sm:p-5 sm:pt-0"
        >
          <div className="flex flex-1 flex-col gap-4">
            <div className="grid flex-1 content-evenly gap-x-6 gap-y-4 sm:grid-cols-2">
              <GaugeRow
                label="CPU"
                percent={systemData?.cpu?.percent}
                history={systemData?.cpu?.history}
                sparkClass="text-primary"
                detail={
                  systemData?.cpu
                    ? `${systemData.cpu.count} 核${
                        systemData.cpu.physical ? `（${systemData.cpu.physical} 物理核）` : ''
                      }${systemData.cpu.freq_mhz ? ` · ${(systemData.cpu.freq_mhz / 1000).toFixed(1)} GHz` : ''}`
                    : '未知'
                }
              />
              <GaugeRow
                label="内存"
                percent={systemData?.memory?.percent}
                history={systemData?.memory?.history}
                sparkClass="text-chart-2"
                detail={
                  systemData?.memory
                    ? `${formatBytes(systemData.memory.used)} / ${formatBytes(systemData.memory.total)}`
                    : '未知'
                }
              />
              <div className="sm:col-span-2">
                <GaugeRow
                  label="磁盘"
                  percent={diskPercent}
                  detail={
                    diskTotals.total > 0
                      ? `${formatBytes(diskTotals.used)} / ${formatBytes(diskTotals.total)}`
                      : '未知'
                  }
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-muted/40 px-3 py-2 text-sm">
              <span className="text-muted-foreground">网络</span>
              <span className="flex items-center gap-4 tabular-nums">
                <span>↓ {formatSpeed(systemData?.network?.download)}</span>
                <span>↑ {formatSpeed(systemData?.network?.upload)}</span>
              </span>
            </div>

            <div className="grid flex-1 content-between gap-x-6 gap-y-2 border-t border-border/50 pt-4 text-xs sm:grid-cols-2">
              {[
                { label: '架构', value: systemInfo?.machine ?? '未知' },
                { label: 'Python', value: systemInfo?.python ?? '未知' },
                { label: '系统运行', value: formatUptime(systemData?.system?.uptime) },
                {
                  label: '交换分区',
                  value: systemData?.swap
                    ? `${systemData.swap.percent ?? '未知'}% · ${formatBytes(systemData.swap.used)} / ${formatBytes(systemData.swap.total)}`
                    : '未知',
                },
                {
                  label: '进程内存',
                  value: systemData?.process ? formatBytes(systemData.process.rss) : '未知',
                },
                {
                  label: '进程线程',
                  value: systemData?.process ? String(systemData.process.threads) : '未知',
                },
                {
                  label: '进程运行',
                  value: formatUptime(systemData?.process?.uptime),
                },
                {
                  label: '累计流量',
                  value: systemData?.network
                    ? `↓ ${formatBytes(systemData.network.total_download)} · ↑ ${formatBytes(systemData.network.total_upload)}`
                    : '未知',
                },
              ].map((item) => (
                <div key={item.label} className="flex min-w-0 items-baseline justify-between gap-2">
                  <span className="shrink-0 text-muted-foreground">{item.label}</span>
                  <span className="min-w-0 truncate text-right font-medium" title={item.value}>
                    {item.value}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </SectionCard>
      </div>
    </div>
  )
}
