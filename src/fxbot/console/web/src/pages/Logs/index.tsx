import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Eraser,
  History,
  Loader2,
  Pause,
  Play,
  Radio,
  RefreshCw,
  Search,
  ShieldAlert,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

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
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { TOKEN_CHANGED_EVENT, getApiErrorMessage } from '@/lib/api/client'
import {
  logsApi,
  type LogHistoryItem,
  type LogStreamEntry,
} from '@/lib/api/ops'

const MAX_LOGS = 2000
const FLUSH_MS = 100
const HISTORY_PAGE_SIZE = 50

type LevelFilter = 'ALL' | 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR'
type HistoryLevel = 'INFO' | 'WARNING' | 'ERROR'
type LogMode = 'live' | 'history'

const LIVE_LEVELS: Array<{ key: LevelFilter; label: string }> = [
  { key: 'ALL', label: '全部' },
  { key: 'DEBUG', label: 'DEBUG' },
  { key: 'INFO', label: 'INFO' },
  { key: 'WARNING', label: '警告' },
  { key: 'ERROR', label: '错误' },
]

const HISTORY_LEVELS: Array<{ key: HistoryLevel; label: string }> = [
  { key: 'INFO', label: 'INFO' },
  { key: 'WARNING', label: '警告' },
  { key: 'ERROR', label: '错误' },
]

const LEVEL_RANK: Record<string, number> = {
  TRACE: 0,
  DEBUG: 0,
  INFO: 1,
  SUCCESS: 1,
  WARNING: 2,
  ERROR: 3,
  CRITICAL: 3,
}

const FILTER_RANK: Record<Exclude<LevelFilter, 'ALL'>, number> = {
  DEBUG: 0,
  INFO: 1,
  WARNING: 2,
  ERROR: 3,
}

function rankOf(level: string): number {
  return LEVEL_RANK[level.toUpperCase()] ?? 1
}

function captureToLevel(value: string): LevelFilter {
  const upper = value.toUpperCase()
  if (upper === 'DEBUG' || upper === 'TRACE') return 'ALL'
  if (upper === 'WARNING') return 'WARNING'
  if (upper === 'ERROR' || upper === 'CRITICAL') return 'ERROR'
  return 'INFO'
}

function levelToCapture(key: LevelFilter): string {
  switch (key) {
    case 'ALL':
    case 'DEBUG':
      return 'DEBUG'
    case 'WARNING':
      return 'WARNING'
    case 'ERROR':
      return 'ERROR'
    default:
      return 'INFO'
  }
}

function formatHistoryTs(ts: string): string {
  return ts ? ts.slice(5, 19).replace('T', ' ') : ''
}

function levelBadgeClass(level: string): string {
  switch (level.toUpperCase()) {
    case 'DEBUG':
    case 'TRACE':
      return 'bg-sky-500/10 text-sky-600 dark:text-sky-400'
    case 'SUCCESS':
      return 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
    case 'WARNING':
      return 'bg-amber-500/10 text-amber-600 dark:text-amber-400'
    case 'ERROR':
    case 'CRITICAL':
      return 'bg-destructive/10 text-destructive'
    default:
      return 'bg-blue-500/10 text-blue-600 dark:text-blue-400'
  }
}

function LevelBadge({ level }: { level: string }) {
  return (
    <span
      className={`inline-flex min-w-[4.5rem] items-center justify-center rounded-full px-1.5 py-0.5 text-2xs font-semibold tracking-wide ${levelBadgeClass(level)}`}
    >
      {level}
    </span>
  )
}

function LevelChips<T extends string>({
  options,
  value,
  onChange,
  disabled,
}: {
  options: Array<{ key: T; label: string }>
  value: T
  onChange: (value: T) => void
  disabled?: boolean
}) {
  return (
    <div className="inline-flex flex-wrap items-center gap-1 rounded-md border border-border/60 bg-muted/40 p-0.5">
      {options.map((option) => (
        <Button
          key={option.key}
          type="button"
          size="sm"
          variant={value === option.key ? 'default' : 'ghost'}
          className="h-7 px-2.5 text-xs"
          disabled={disabled}
          onClick={() => onChange(option.key)}
        >
          {option.label}
        </Button>
      ))}
    </div>
  )
}

function SearchInput({
  value,
  onChange,
  onEnter,
  placeholder,
  className,
}: {
  value: string
  onChange: (value: string) => void
  onEnter?: () => void
  placeholder: string
  className?: string
}) {
  return (
    <div className={`relative min-w-[160px] flex-1 basis-[200px] ${className ?? ''}`}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
      <Input
        value={value}
        placeholder={placeholder}
        className="h-9 pl-8 text-xs"
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') onEnter?.()
        }}
      />
    </div>
  )
}

export default function LogsPage() {
  const [mode, setMode] = useState<LogMode>('live')

  // 实时日志
  const [entries, setEntries] = useState<LogStreamEntry[]>([])
  const [levelFilter, setLevelFilter] = useState<LevelFilter>('ALL')
  const [keyword, setKeyword] = useState('')
  const [paused, setPaused] = useState(false)
  const [connectionStatus, setConnectionStatus] = useState('连接中')
  const [newCount, setNewCount] = useState(0)
  const [lossNotice, setLossNotice] = useState('')
  const [captureLevel, setCaptureLevel] = useState('INFO')
  const [captureError, setCaptureError] = useState<string | null>(null)

  const entriesRef = useRef<LogStreamEntry[]>([])
  const pendingRef = useRef<LogStreamEntry[]>([])
  const flushTimerRef = useRef<number | null>(null)
  const sourceRef = useRef<EventSource | null>(null)
  const lastSeqRef = useRef<number | null>(null)
  const lastBootRef = useRef<string | null>(null)
  const lostCountRef = useRef(0)
  const pausedRef = useRef(false)
  const atBottomRef = useRef(true)
  const listRef = useRef<HTMLDivElement | null>(null)

  // 历史日志
  const [historyLevel, setHistoryLevel] = useState<HistoryLevel>('INFO')
  const [historyKeyword, setHistoryKeyword] = useState('')
  const [sinceInput, setSinceInput] = useState('')
  const [untilInput, setUntilInput] = useState('')
  const [historyItems, setHistoryItems] = useState<LogHistoryItem[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [historyPage, setHistoryPage] = useState(1)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [historyError, setHistoryError] = useState<unknown>(null)
  const [clearOpen, setClearOpen] = useState(false)
  const [clearing, setClearing] = useState(false)

  function commitEntries(next: LogStreamEntry[]) {
    entriesRef.current = next
    setEntries(next)
  }

  function scrollToBottom() {
    window.requestAnimationFrame(() => {
      const element = listRef.current
      if (element) element.scrollTop = element.scrollHeight
      atBottomRef.current = true
      setNewCount(0)
    })
  }

  function flushPending() {
    flushTimerRef.current = null
    const batch = pendingRef.current
    pendingRef.current = []
    if (batch.length === 0) return

    let next = [...entriesRef.current]
    let appended = 0
    for (const entry of batch) {
      if (entry.boot !== lastBootRef.current) {
        next = []
        lastSeqRef.current = null
        lostCountRef.current = 0
        lastBootRef.current = entry.boot
        setLossNotice('')
        setNewCount(0)
      }
      if (!Number.isFinite(entry.seq)) continue
      if (lastSeqRef.current !== null && entry.seq <= lastSeqRef.current) continue
      if (lastSeqRef.current !== null && entry.seq !== lastSeqRef.current + 1) {
        lostCountRef.current += entry.seq - lastSeqRef.current - 1
        setLossNotice(`日志有丢失（累计 ${lostCountRef.current} 条）`)
      }
      lastSeqRef.current = entry.seq
      next.push(entry)
      appended += 1
    }
    if (appended === 0) return
    if (next.length > MAX_LOGS) next = next.slice(next.length - MAX_LOGS)
    commitEntries(next)
    if (!pausedRef.current && atBottomRef.current) {
      scrollToBottom()
    } else {
      setNewCount((count) => count + appended)
    }
  }

  function scheduleFlush() {
    if (flushTimerRef.current === null) {
      flushTimerRef.current = window.setTimeout(flushPending, FLUSH_MS)
    }
  }

  function handleLiveMessage(event: MessageEvent<string>) {
    try {
      const entry = JSON.parse(event.data) as LogStreamEntry
      if (pendingRef.current.length >= MAX_LOGS) {
        pendingRef.current.splice(0, pendingRef.current.length - MAX_LOGS + 1)
      }
      pendingRef.current.push(entry)
      scheduleFlush()
    } catch {
      toast.warning('收到无法解析的实时日志')
    }
  }

  function connect() {
    sourceRef.current?.close()
    const source = new EventSource(logsApi.streamUrl())
    sourceRef.current = source
    setConnectionStatus('连接中')
    source.onopen = () => setConnectionStatus('已连接')
    source.onmessage = handleLiveMessage
    source.onerror = () => {
      setConnectionStatus(
        source.readyState === EventSource.CLOSED ? '已断开' : '重连中',
      )
    }
  }

  async function loadLevel() {
    try {
      const result = await logsApi.getLevel()
      setCaptureLevel(result.level)
      setLevelFilter(captureToLevel(result.level))
      setCaptureError(null)
    } catch (levelError) {
      setCaptureError(getApiErrorMessage(levelError, '读取实时采集级别失败'))
    }
  }

  async function selectLevel(key: LevelFilter) {
    const previous = levelFilter
    setLevelFilter(key)
    try {
      const result = await logsApi.setLevel(levelToCapture(key))
      setCaptureLevel(result.level)
      setCaptureError(null)
      toast.success(`实时采集级别已切换为 ${result.level}`)
    } catch (levelError) {
      setLevelFilter(previous)
      const message = getApiErrorMessage(levelError, '切换采集级别失败')
      setCaptureError(message)
      toast.error(message)
    }
  }

  function togglePaused() {
    const next = !pausedRef.current
    pausedRef.current = next
    setPaused(next)
    if (!next && atBottomRef.current) scrollToBottom()
  }

  function clearLive() {
    commitEntries([])
    pendingRef.current = []
    if (flushTimerRef.current !== null) {
      window.clearTimeout(flushTimerRef.current)
      flushTimerRef.current = null
    }
    setNewCount(0)
    setLossNotice('')
    lostCountRef.current = 0
  }

  function handleScroll() {
    const element = listRef.current
    if (!element) return
    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 32
    atBottomRef.current = nearBottom
    if (nearBottom) setNewCount(0)
  }

  async function fetchHistory(
    page = 1,
    overrides?: {
      level?: HistoryLevel
      keyword?: string
      since?: string
      until?: string
    },
  ) {
    const level = overrides?.level ?? historyLevel
    const search = overrides?.keyword ?? historyKeyword
    const since = overrides?.since ?? sinceInput
    const until = overrides?.until ?? untilInput
    setLoadingHistory(true)
    setHistoryError(null)
    setHistoryPage(page)
    try {
      const result = await logsApi.history({
        level,
        keyword: search,
        since: since ? new Date(since).getTime() : null,
        until: until ? new Date(until).getTime() : null,
        page,
        pageSize: HISTORY_PAGE_SIZE,
      })
      setHistoryItems(result.items ?? [])
      setHistoryTotal(result.total ?? 0)
    } catch (loadError) {
      setHistoryError(loadError)
      toast.error(getApiErrorMessage(loadError, '加载历史日志失败'))
    } finally {
      setLoadingHistory(false)
    }
  }

  async function clearHistory() {
    setClearing(true)
    try {
      await logsApi.clearHistory()
      toast.success('已清空历史日志')
      setClearOpen(false)
      void fetchHistory(1)
    } catch (clearError) {
      toast.error(getApiErrorMessage(clearError, '清空历史日志失败'))
    } finally {
      setClearing(false)
    }
  }

  function switchMode(next: LogMode) {
    if (next === mode) {
      if (next === 'history') void fetchHistory(historyPage)
      else scrollToBottom()
      return
    }
    setMode(next)
    if (next === 'history') void fetchHistory(1)
    else scrollToBottom()
  }

  function resetHistory() {
    setHistoryLevel('INFO')
    setHistoryKeyword('')
    setSinceInput('')
    setUntilInput('')
    void fetchHistory(1, { level: 'INFO', keyword: '', since: '', until: '' })
  }

  useEffect(() => {
    connect()
    void loadLevel()
    const onTokenChanged = () => {
      connect()
      void loadLevel()
    }
    window.addEventListener(TOKEN_CHANGED_EVENT, onTokenChanged)
    return () => {
      window.removeEventListener(TOKEN_CHANGED_EVENT, onTokenChanged)
      sourceRef.current?.close()
      sourceRef.current = null
      if (flushTimerRef.current !== null) window.clearTimeout(flushTimerRef.current)
      flushTimerRef.current = null
      pendingRef.current = []
    }
    // 实时连接只在页面生命周期和 Token 变化时重连。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const filtered = useMemo(() => {
    const query = keyword.trim().toLowerCase()
    return entries.filter((entry) => {
      const levelMatch =
        levelFilter === 'ALL' || rankOf(entry.level) >= FILTER_RANK[levelFilter]
      const keywordMatch =
        !query ||
        `${entry.time} ${entry.level} ${entry.name} ${entry.text}`.toLowerCase().includes(query)
      return levelMatch && keywordMatch
    })
  }, [entries, levelFilter, keyword])

  const totalPages = Math.max(1, Math.ceil(historyTotal / HISTORY_PAGE_SIZE))
  const connected = connectionStatus === '已连接'

  const header = (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold tracking-tight">运行日志</h1>
        <p className="text-sm text-muted-foreground">
          实时追踪进程输出，或查询已落库的历史日志；历史库固定保留 INFO 及以上。
        </p>
      </div>
      <div className={headerActionRowClass}>
        <div className="inline-flex items-center gap-1 rounded-md border border-border/60 bg-muted/40 p-0.5">
          <Button
            type="button"
            size="sm"
            variant={mode === 'live' ? 'default' : 'ghost'}
            className="h-7 px-3 text-xs"
            onClick={() => switchMode('live')}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${connected ? 'bg-emerald-500' : 'bg-amber-500'}`}
            />
            <Radio className="h-3.5 w-3.5" />
            实时
          </Button>
          <Button
            type="button"
            size="sm"
            variant={mode === 'history' ? 'default' : 'ghost'}
            className="h-7 px-3 text-xs"
            onClick={() => switchMode('history')}
          >
            <History className="h-3.5 w-3.5" />
            历史记录
          </Button>
        </div>
      </div>
    </div>
  )

  return (
    <PinnedPage
      header={header}
      bodyClassName="flex min-h-0 flex-1 flex-col !overflow-hidden"
    >
      <Card className="flex min-h-[520px] min-w-0 flex-1 flex-col overflow-hidden">
        {mode === 'live' ? (
          <>
            <div className="flex flex-wrap items-center gap-2 border-b border-border/60 p-3">
              <LevelChips
                options={LIVE_LEVELS}
                value={levelFilter}
                onChange={(value) => void selectLevel(value)}
              />
              <SearchInput
                value={keyword}
                onChange={setKeyword}
                placeholder="搜索时间 / 级别 / 模块 / 内容"
              />
              <Button type="button" size="sm" variant="outline" className="h-9" onClick={togglePaused}>
                {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                {paused ? '继续滚动' : '暂停滚动'}
              </Button>
              <Button type="button" size="sm" variant="outline" className="h-9" onClick={clearLive}>
                <Eraser className="h-3.5 w-3.5" />
                清屏
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-9"
                onClick={() => connect()}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                重连
              </Button>
              <div className="ml-auto flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <Radio className="h-3.5 w-3.5" />
                  采集 {captureLevel}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      connected ? 'bg-emerald-500' : 'bg-amber-500'
                    }`}
                  />
                  {connectionStatus}
                </span>
                <span className="tabular-nums">{filtered.length} 行</span>
              </div>
            </div>
            <div className="border-b border-border/60 bg-muted/20 px-3 py-1.5 text-xs text-muted-foreground">
              级别按钮同时设置显示过滤和服务端实时采集级别；重启后实时采集级别会恢复为 INFO。
              {captureError && <span className="ml-2 text-destructive">{captureError}</span>}
            </div>
            {lossNotice && (
              <div className="border-b border-border/60 bg-destructive/10 px-3 py-1.5 text-xs text-destructive">
                {lossNotice}
              </div>
            )}

            <div className="hidden shrink-0 grid-cols-[7.25rem_4.75rem_minmax(7rem,0.8fr)_minmax(18rem,2.4fr)] gap-3 border-b border-border/60 bg-muted/30 px-4 py-2 text-2xs font-semibold tracking-wide text-muted-foreground sm:grid">
              <span>时间</span>
              <span>级别</span>
              <span>模块</span>
              <span>内容</span>
            </div>
            <div
              ref={listRef}
              className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden"
              onScroll={handleScroll}
            >
              {filtered.length === 0 ? (
                <div className="flex h-full min-h-[240px] flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                  <Radio className="h-6 w-6" />
                  暂无实时日志，等待进程输出…
                </div>
              ) : (
                filtered.map((entry) => (
                  <div
                    key={`${entry.boot}:${entry.seq}`}
                    className="grid grid-cols-1 gap-1 border-b border-border/40 px-4 py-1.5 font-mono text-xs leading-relaxed hover:bg-muted/30 sm:grid-cols-[7.25rem_4.75rem_minmax(7rem,0.8fr)_minmax(18rem,2.4fr)] sm:gap-3"
                  >
                    <span className="tabular-nums text-muted-foreground">{entry.time}</span>
                    <span>
                      <LevelBadge level={entry.level} />
                    </span>
                    <span className="truncate text-muted-foreground" title={entry.name}>
                      {entry.name || '—'}
                    </span>
                    <span className="whitespace-pre-wrap break-words text-foreground">
                      {entry.text}
                    </span>
                  </div>
                ))
              )}
            </div>
            {newCount > 0 && (
              <div className="shrink-0 border-t border-border/60 p-2 text-center">
                <Button type="button" size="sm" variant="outline" onClick={scrollToBottom}>
                  查看 {newCount} 条新日志
                </Button>
              </div>
            )}
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 border-b border-border/60 p-3">
              <LevelChips
                options={HISTORY_LEVELS}
                value={historyLevel}
                onChange={setHistoryLevel}
                disabled={loadingHistory}
              />
              <SearchInput
                value={historyKeyword}
                onChange={setHistoryKeyword}
                onEnter={() => void fetchHistory(1)}
                placeholder="关键字 / 模块名"
              />
              <Input
                type="datetime-local"
                aria-label="开始时间"
                value={sinceInput}
                className="h-9 w-[11.5rem] text-xs"
                onChange={(event) => setSinceInput(event.target.value)}
              />
              <span className="text-xs text-muted-foreground">至</span>
              <Input
                type="datetime-local"
                aria-label="结束时间"
                value={untilInput}
                className="h-9 w-[11.5rem] text-xs"
                onChange={(event) => setUntilInput(event.target.value)}
              />
              <Button
                type="button"
                size="sm"
                className="h-9"
                disabled={loadingHistory}
                onClick={() => void fetchHistory(1)}
              >
                {loadingHistory ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
                查询
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-9"
                disabled={loadingHistory}
                onClick={resetHistory}
              >
                重置
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="h-9 text-destructive hover:text-destructive"
                disabled={clearing}
                onClick={() => setClearOpen(true)}
              >
                <Trash2 className="h-3.5 w-3.5" />
                清空历史
              </Button>
              <span className="ml-auto text-xs tabular-nums text-muted-foreground">
                共 {historyTotal} 条
              </span>
            </div>

            {historyError && (
              <div className="border-b border-border/60 p-3">
                <Alert variant="destructive">
                  <ShieldAlert className="h-4 w-4" />
                  <AlertTitle>加载历史日志失败</AlertTitle>
                  <AlertDescription className="space-y-2">
                    <p>{getApiErrorMessage(historyError, '请稍后重试')}</p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void fetchHistory(historyPage)}
                    >
                      <RefreshCw className="h-4 w-4" />
                      重试
                    </Button>
                  </AlertDescription>
                </Alert>
              </div>
            )}

            <div className="hidden shrink-0 grid-cols-[7.25rem_4.75rem_minmax(7rem,0.8fr)_minmax(18rem,2.4fr)] gap-3 border-b border-border/60 bg-muted/30 px-4 py-2 text-2xs font-semibold tracking-wide text-muted-foreground sm:grid">
              <span>时间</span>
              <span>级别</span>
              <span>模块</span>
              <span>内容</span>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
              {loadingHistory && historyItems.length === 0 ? (
                <div className="flex h-full min-h-[240px] items-center justify-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-5 w-5 animate-spin" />
                  加载中…
                </div>
              ) : historyItems.length === 0 ? (
                <div className="flex h-full min-h-[240px] flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                  <History className="h-6 w-6" />
                  暂无历史日志
                </div>
              ) : (
                historyItems.map((item) => (
                  <div
                    key={item.id}
                    className="grid grid-cols-1 gap-1 border-b border-border/40 px-4 py-1.5 font-mono text-xs leading-relaxed hover:bg-muted/30 sm:grid-cols-[7.25rem_4.75rem_minmax(7rem,0.8fr)_minmax(18rem,2.4fr)] sm:gap-3"
                  >
                    <span className="tabular-nums text-muted-foreground">
                      {formatHistoryTs(item.ts)}
                    </span>
                    <span>
                      <LevelBadge level={item.level} />
                    </span>
                    <span className="truncate text-muted-foreground" title={item.name}>
                      {item.name || '—'}
                    </span>
                    <span className="whitespace-pre-wrap break-words text-foreground">
                      {item.text}
                    </span>
                  </div>
                ))
              )}
            </div>
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-border/60 p-2">
              <span className="text-xs text-muted-foreground">
                第 {historyPage} / {totalPages} 页 · 每页 {HISTORY_PAGE_SIZE} 条
              </span>
              <div className="flex gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={loadingHistory || historyPage <= 1}
                  onClick={() => void fetchHistory(historyPage - 1)}
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  上一页
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={loadingHistory || historyPage >= totalPages}
                  onClick={() => void fetchHistory(historyPage + 1)}
                >
                  下一页
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>

      <AlertDialog open={clearOpen} onOpenChange={(open) => (!clearing ? setClearOpen(open) : undefined)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>清空历史日志</AlertDialogTitle>
            <AlertDialogDescription>
              确认清空已落库的历史日志？该操作不可撤销，实时日志缓冲区不受影响。
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={clearing}>取消</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={clearing}
              onClick={(event) => {
                event.preventDefault()
                void clearHistory()
              }}
            >
              {clearing ? '清空中…' : '清空'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PinnedPage>
  )
}
