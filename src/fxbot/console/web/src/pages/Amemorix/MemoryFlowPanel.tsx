import { useEffect, useState } from 'react'
import { Eye, RefreshCw, Search } from 'lucide-react'
import { toast } from 'sonner'

import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/memory/feedback'
import { formatTime } from '@/components/memory/format'
import { JsonView } from '@/components/memory/json-view'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
  amemorixApi,
  type AmemorixGraph,
  type AmemorixGraphNodeDetail,
  type AmemorixProfile,
  type AmemorixProfileDetail,
  type AmemorixRecord,
  type AmemorixRecordDetail,
  type AmemorixTimelineItem,
} from '@/lib/api/memory'
import { cn } from '@/lib/utils'

const CATEGORY_LABELS: Record<string, string> = {
  paragraph: '段落',
  episode: '情景',
  fact: '事实',
  delete: '删除',
  feedback: '反馈',
  correction: '修正',
}

const EVENT_LABELS: Record<string, string> = {
  paragraph_created: '新增段落',
  paragraph_updated: '更新段落',
  paragraph_deleted: '删除段落',
  episode_created: '生成情景',
  fact_created: '写入事实',
  fact_retracted: '撤回事实',
  memory_deleted: '删除记忆',
  memory_restored: '恢复记忆',
  feedback_correction: '反馈纠错',
  memory_correction: '模糊修正',
}

function metadataList(metadata: Record<string, unknown>, key: string): string[] {
  const value = metadata[key]
  return Array.isArray(value) ? value.map((item) => String(item)) : []
}

/* ------------------------------------------------------------------ */
/* 情景片段                                                            */
/* ------------------------------------------------------------------ */

function EpisodeView({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<AmemorixRecord[]>([])
  const [queryDraft, setQueryDraft] = useState('')
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<AmemorixRecord | null>(null)
  const [detail, setDetail] = useState<AmemorixRecordDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await amemorixApi.episodes(tenant, query)
      setItems(result.items)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载情景片段失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, query])

  const openDetail = async (row: AmemorixRecord) => {
    setSelected(row)
    setDetail(null)
    setDetailLoading(true)
    try {
      setDetail(await amemorixApi.record(tenant, row.type, row.id))
    } catch (detailError) {
      toast.error(getApiErrorMessage(detailError, '加载情景详情失败'))
      setSelected(null)
    } finally {
      setDetailLoading(false)
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-[220px] flex-1 space-y-1">
          <Label className="text-xs">搜索</Label>
          <div className="flex gap-2">
            <Input
              value={queryDraft}
              placeholder="标题、摘要或参与者"
              onChange={(event) => setQueryDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') setQuery(queryDraft.trim())
              }}
            />
            <Button variant="outline" onClick={() => setQuery(queryDraft.trim())}>
              <Search className="h-4 w-4" />
              查询
            </Button>
          </div>
        </div>
        <Button variant="outline" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          刷新
        </Button>
      </div>

      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
      {loading && items.length === 0 ? (
        <LoadingBlock label="正在加载情景片段…" rows={3} />
      ) : items.length === 0 ? (
        <EmptyBlock title="还没有情景片段" description="情景由段落自动生成，用于回忆一段对话的前后脉络。" />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="min-w-[260px]">标题</TableHead>
              <TableHead className="min-w-[180px]">参与者</TableHead>
              <TableHead>段落</TableHead>
              <TableHead>时间</TableHead>
              <TableHead className="text-right">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((row) => (
              <TableRow key={row.id} className="cursor-pointer" onClick={() => void openDetail(row)}>
                <TableCell>
                  <div className="font-medium">{row.title || '—'}</div>
                  <div className="line-clamp-2 text-xs text-muted-foreground">{row.summary || '—'}</div>
                </TableCell>
                <TableCell className="max-w-[220px] truncate text-xs">
                  {metadataList(row.metadata, 'participants').join('、') || '—'}
                </TableCell>
                <TableCell>{String(row.metadata.paragraph_count ?? '—')}</TableCell>
                <TableCell className="text-xs">{formatTime(row.updated_at || row.created_at)}</TableCell>
                <TableCell>
                  <div className="flex justify-end">
                    <Button variant="ghost" size="sm" onClick={() => void openDetail(row)}>
                      <Eye className="h-3.5 w-3.5" />
                      详情
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <Dialog
        open={Boolean(selected)}
        onOpenChange={(next) => {
          if (!next) {
            setSelected(null)
            setDetail(null)
          }
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{selected?.title || '情景详情'}</DialogTitle>
            <DialogDescription>{selected ? formatTime(selected.updated_at || selected.created_at) : ''}</DialogDescription>
          </DialogHeader>
          {detailLoading ? (
            <LoadingBlock label="正在加载详情…" rows={3} />
          ) : detail ? (
            <div className="space-y-3 text-sm">
              <p className="whitespace-pre-wrap break-words">{detail.record.summary || '—'}</p>
              <JsonView value={detail.record.metadata} maxHeight="14rem" />
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">
                  关联段落（{detail.paragraphs.length}）
                </div>
                {detail.paragraphs.map((paragraph) => (
                  <div key={paragraph.hash} className="mb-2 rounded-md border bg-muted/30 p-2">
                    <p className="whitespace-pre-wrap break-words text-sm">{paragraph.content}</p>
                    <p className="mt-1 text-2xs text-muted-foreground">{formatTime(paragraph.created_at)}</p>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">未获取到详情。</p>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setSelected(null)}>
              关闭
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 人物画像                                                            */
/* ------------------------------------------------------------------ */

function ProfileView({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<AmemorixProfile[]>([])
  const [queryDraft, setQueryDraft] = useState('')
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<AmemorixProfile | null>(null)
  const [detail, setDetail] = useState<AmemorixProfileDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await amemorixApi.profiles(tenant, query)
      setItems(result.items)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载人物画像失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, query])

  const openDetail = async (row: AmemorixProfile) => {
    setSelected(row)
    setDetail(null)
    setDetailLoading(true)
    try {
      setDetail(await amemorixApi.profile(tenant, row.person_id))
    } catch (detailError) {
      toast.error(getApiErrorMessage(detailError, '加载画像详情失败'))
      setSelected(null)
    } finally {
      setDetailLoading(false)
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-[220px] flex-1 space-y-1">
          <Label className="text-xs">搜索</Label>
          <div className="flex gap-2">
            <Input
              value={queryDraft}
              placeholder="按姓名或画像内容搜索"
              onChange={(event) => setQueryDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') setQuery(queryDraft.trim())
              }}
            />
            <Button variant="outline" onClick={() => setQuery(queryDraft.trim())}>
              <Search className="h-4 w-4" />
              查询
            </Button>
          </div>
        </div>
        <Button variant="outline" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          刷新
        </Button>
      </div>

      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
      {loading && items.length === 0 ? (
        <LoadingBlock label="正在加载人物画像…" rows={3} />
      ) : items.length === 0 ? (
        <EmptyBlock title="还没有人物画像" description="积累足够的人物事实后会生成画像。" />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="min-w-[160px]">人物</TableHead>
              <TableHead className="min-w-[280px]">画像</TableHead>
              <TableHead>事实</TableHead>
              <TableHead>版本</TableHead>
              <TableHead>更新时间</TableHead>
              <TableHead className="text-right">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((row) => (
              <TableRow key={row.person_id} className="cursor-pointer" onClick={() => void openDetail(row)}>
                <TableCell>
                  <div className="font-medium">{row.name || row.user_id || row.person_id}</div>
                  <div className="font-mono text-2xs text-muted-foreground">{row.user_id || row.platform}</div>
                </TableCell>
                <TableCell className="max-w-[360px]">
                  <div className="line-clamp-2 text-xs text-muted-foreground">{row.profile_text || '尚未生成画像正文'}</div>
                </TableCell>
                <TableCell className="tabular-nums">{row.fact_count}</TableCell>
                <TableCell>{row.profile_version}</TableCell>
                <TableCell className="text-xs">{formatTime(row.updated_at)}</TableCell>
                <TableCell>
                  <div className="flex justify-end">
                    <Button variant="ghost" size="sm" onClick={() => void openDetail(row)}>
                      <Eye className="h-3.5 w-3.5" />
                      详情
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <Dialog
        open={Boolean(selected)}
        onOpenChange={(next) => {
          if (!next) {
            setSelected(null)
            setDetail(null)
          }
        }}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{selected?.name || '人物画像'}</DialogTitle>
            <DialogDescription>{selected ? `${selected.platform} · ${selected.user_id}` : ''}</DialogDescription>
          </DialogHeader>
          {detailLoading ? (
            <LoadingBlock label="正在加载画像…" rows={3} />
          ) : detail ? (
            <div className="space-y-3 text-sm">
              <div className="grid gap-2 rounded-lg bg-muted/40 p-3 sm:grid-cols-2">
                <span>版本：{detail.profile.profile_version}</span>
                <span>更新：{formatTime(detail.profile.updated_at)}</span>
                <span>过期：{formatTime(detail.profile.expires_at)}</span>
                <span>别名覆盖：{detail.profile.alias_override ? '是' : '否'}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {detail.profile.aliases.length === 0 ? (
                  <span className="text-xs text-muted-foreground">没有别名</span>
                ) : (
                  detail.profile.aliases.map((alias) => (
                    <Badge key={alias} variant="outline">
                      {alias}
                    </Badge>
                  ))
                )}
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">画像正文</div>
                <p className="whitespace-pre-wrap break-words rounded-md border bg-muted/30 p-3">
                  {detail.profile.profile_text || '尚未生成画像正文'}
                </p>
              </div>
              <div>
                <div className="mb-1 text-xs font-medium text-muted-foreground">
                  人物事实（{detail.facts.length}）
                </div>
                {detail.facts.length === 0 ? (
                  <p className="text-sm text-muted-foreground">没有事实。</p>
                ) : (
                  detail.facts.map((fact) => (
                    <div key={fact.id} className="mb-2 rounded-md border bg-muted/30 p-2">
                      <div className="flex items-start justify-between gap-2">
                        <span className="break-words">{fact.title}</span>
                        <Badge variant="outline">{fact.status}</Badge>
                      </div>
                      <div className="mt-1 text-2xs text-muted-foreground">{formatTime(fact.updated_at)}</div>
                    </div>
                  ))
                )}
              </div>
              <details className="rounded-lg border p-3">
                <summary className="cursor-pointer text-sm font-medium">人物原始信息</summary>
                <div className="mt-2">
                  <JsonView value={detail.person} maxHeight="14rem" />
                </div>
              </details>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">未获取到画像。</p>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setSelected(null)}>
              关闭
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 关系图谱                                                            */
/* ------------------------------------------------------------------ */

function GraphView({ tenant }: { tenant: string }) {
  const [graph, setGraph] = useState<AmemorixGraph>({ nodes: [], edges: [], total_nodes: 0, total_edges: 0 })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [keyword, setKeyword] = useState('')
  const [selectedNode, setSelectedNode] = useState('')
  const [nodeDetail, setNodeDetail] = useState<AmemorixGraphNodeDetail | null>(null)
  const [nodeLoading, setNodeLoading] = useState(false)
  const [nodeError, setNodeError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await amemorixApi.graph(tenant)
      setGraph(result)
      setSelectedNode('')
      setNodeDetail(null)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载关系图谱失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant])

  const openNode = async (node: string) => {
    setSelectedNode(node)
    setNodeDetail(null)
    setNodeError(null)
    setNodeLoading(true)
    try {
      setNodeDetail(await amemorixApi.graphNode(tenant, node))
    } catch (detailError) {
      setNodeError(getApiErrorMessage(detailError, '加载节点详情失败'))
    } finally {
      setNodeLoading(false)
    }
  }

  const filteredNodes = keyword.trim()
    ? graph.nodes.filter((node) => node.name.toLowerCase().includes(keyword.trim().toLowerCase()))
    : graph.nodes

  if (loading && graph.nodes.length === 0) return <LoadingBlock label="正在加载关系图谱…" rows={4} />
  if (error && graph.nodes.length === 0) return <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />

  return (
    <div className="space-y-3">
      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
        <span>
          实体 {graph.total_nodes} · 关系边 {graph.total_edges}
        </span>
        <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          刷新
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(240px,320px)_minmax(0,1fr)]">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">实体</CardTitle>
            <Input
              value={keyword}
              placeholder="过滤实体名称"
              onChange={(event) => setKeyword(event.target.value)}
            />
          </CardHeader>
          <CardContent>
            {filteredNodes.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">没有实体</p>
            ) : (
              <div className="flex max-h-[480px] flex-wrap gap-1.5 overflow-auto pr-1">
                {filteredNodes.map((node) => (
                  <button
                    key={node.id}
                    type="button"
                    className={cn(
                      'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-colors',
                      selectedNode === node.name
                        ? 'border-primary bg-primary/10 text-primary'
                        : 'bg-card text-foreground hover:border-primary/60',
                    )}
                    onClick={() => void openNode(node.name)}
                  >
                    <span>{node.name}</span>
                    <span className="text-muted-foreground">{node.appearance_count}</span>
                  </button>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{selectedNode || '节点详情'}</CardTitle>
            <p className="text-xs text-muted-foreground">选择左侧实体查看关系与证据段落；过滤仅作用于已加载实体。</p>
          </CardHeader>
          <CardContent className="space-y-3">
            {nodeLoading ? (
              <LoadingBlock label="正在加载节点详情…" rows={2} />
            ) : nodeError ? (
              <ErrorBlock message={nodeError} onRetry={() => void openNode(selectedNode)} retrying={nodeLoading} />
            ) : nodeDetail ? (
              <>
                <div>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                    相关关系（{nodeDetail.relations.length}）
                  </div>
                  {nodeDetail.relations.length === 0 ? (
                    <p className="text-sm text-muted-foreground">没有关系。</p>
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>主体</TableHead>
                          <TableHead>谓词</TableHead>
                          <TableHead>客体</TableHead>
                          <TableHead>置信度</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {nodeDetail.relations.map((relation, index) => (
                          <TableRow key={String(relation.hash ?? index)}>
                            <TableCell>{String(relation.subject ?? '—')}</TableCell>
                            <TableCell>{String(relation.predicate ?? '—')}</TableCell>
                            <TableCell>{String(relation.object ?? '—')}</TableCell>
                            <TableCell>{Number(relation.confidence ?? 0).toFixed(2)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </div>
                <div>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                    证据段落（{nodeDetail.paragraphs.length}）
                  </div>
                  {nodeDetail.paragraphs.length === 0 ? (
                    <p className="text-sm text-muted-foreground">没有证据段落。</p>
                  ) : (
                    <div className="max-h-[300px] space-y-2 overflow-auto pr-1">
                      {nodeDetail.paragraphs.map((paragraph) => (
                        <div key={paragraph.hash} className="rounded-md border bg-muted/30 p-2">
                          <p className="whitespace-pre-wrap break-words text-sm">{paragraph.content}</p>
                          <p className="mt-1 text-2xs text-muted-foreground">{formatTime(paragraph.created_at)}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                <details className="rounded-lg border p-3">
                  <summary className="cursor-pointer text-sm font-medium">节点原始信息</summary>
                  <div className="mt-2">
                    <JsonView value={nodeDetail.node} maxHeight="12rem" />
                  </div>
                </details>
              </>
            ) : (
              <p className="py-8 text-center text-sm text-muted-foreground">选择左侧实体查看关系与证据。</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 记忆流时间线                                                        */
/* ------------------------------------------------------------------ */

function TimelineView({ tenant }: { tenant: string }) {
  const [items, setItems] = useState<AmemorixTimelineItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await amemorixApi.timeline(tenant)
      setItems(result.items)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载记忆流失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant])

  if (loading && items.length === 0) return <LoadingBlock label="正在加载记忆流…" rows={4} />
  if (error && items.length === 0) return <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />

  return (
    <div className="space-y-3">
      {error && <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />}
      <div className="flex justify-end">
        <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
          <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
          刷新
        </Button>
      </div>
      {items.length === 0 ? (
        <EmptyBlock title="没有记忆变更" description="记忆写入、更新、删除与修正会在这里形成时间线。" />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>时间</TableHead>
              <TableHead>类型</TableHead>
              <TableHead>事件</TableHead>
              <TableHead className="min-w-[320px]">内容</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((row) => (
              <TableRow key={row.id}>
                <TableCell className="text-xs">{formatTime(row.timestamp)}</TableCell>
                <TableCell>
                  <Badge variant="outline">{CATEGORY_LABELS[row.category] ?? row.category}</Badge>
                </TableCell>
                <TableCell>{EVENT_LABELS[row.event_type] ?? row.event_type}</TableCell>
                <TableCell>
                  <div className="truncate font-medium" title={row.title}>
                    {row.title}
                  </div>
                  <div className="line-clamp-2 text-xs text-muted-foreground">{row.summary || '—'}</div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 容器                                                                */
/* ------------------------------------------------------------------ */

type FlowTab = 'episodes' | 'profiles' | 'graph' | 'timeline'

const FLOW_TABS: Array<{ key: FlowTab; label: string }> = [
  { key: 'episodes', label: '情景片段' },
  { key: 'profiles', label: '人物画像' },
  { key: 'graph', label: '关系图谱' },
  { key: 'timeline', label: '记忆流' },
]

export function MemoryFlowPanel({ tenant }: { tenant: string }) {
  const [tab, setTab] = useState<FlowTab>('episodes')
  return (
    <div className="space-y-3">
      <TabButtonGroup
        value={tab}
        onValueChange={(value) => setTab(value as FlowTab)}
        className="w-full sm:w-auto"
        options={FLOW_TABS.map((item) => ({ value: item.key, label: item.label }))}
      />
      {tab === 'episodes' && <EpisodeView tenant={tenant} />}
      {tab === 'profiles' && <ProfileView tenant={tenant} />}
      {tab === 'graph' && <GraphView tenant={tenant} />}
      {tab === 'timeline' && <TimelineView tenant={tenant} />}
    </div>
  )
}
