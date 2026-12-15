import { useEffect, useState, type ReactNode } from 'react'
import { BookOpen, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { getApiErrorMessage } from '@/lib/api/client'
import { aiPersonaApi } from '@/lib/api/ai'
import { cn } from '@/lib/utils'
import { KnowledgeDialog } from './KnowledgeDialog'
import { PersonaDialog } from './PersonaDialog'
import { personaPreview } from './personaText'

interface PersonaRow {
  key: string
  desc: string
  knowledgeCount: number | null
  knowledgeError: string | null
}

export default function PersonasPage() {
  const [personas, setPersonas] = useState<PersonaRow[]>([])
  const [defaultPersona, setDefaultPersona] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<PersonaRow | null>(null)
  const [knowledgePersona, setKnowledgePersona] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<PersonaRow | null>(null)
  const [deleting, setDeleting] = useState(false)

  const loadCounts = async (keys: string[]) => {
    const results = await Promise.all(
      keys.map(async (key) => {
        try {
          const stats = await aiPersonaApi.getKnowledgeStats(key)
          return { key, count: stats.count as number | null, error: null as string | null }
        } catch (countError) {
          return {
            key,
            count: null,
            error: getApiErrorMessage(countError, '知识库不可用'),
          }
        }
      }),
    )
    setPersonas((prev) =>
      prev.map((row) => {
        const result = results.find((item) => item.key === row.key)
        return result ? { ...row, knowledgeCount: result.count, knowledgeError: result.error } : row
      }),
    )
  }

  const load = async (refresh = false) => {
    if (refresh) setRefreshing(true)
    else if (personas.length === 0) setLoading(true)
    setError(null)
    try {
      const data = await aiPersonaApi.getPersonas(refresh)
      setDefaultPersona(data.default || '')
      const rows = Object.entries(data.items || {}).map<PersonaRow>(([key, desc]) => ({
        key,
        desc: String(desc || ''),
        knowledgeCount: null,
        knowledgeError: null,
      }))
      setPersonas(rows)
      void loadCounts(rows.map((row) => row.key))
    } catch (loadError) {
      const message = getApiErrorMessage(loadError, '加载人格失败')
      setError(message)
      toast.error(message)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const openCreate = () => {
    setEditing(null)
    setDialogOpen(true)
  }

  const openEdit = (row: PersonaRow) => {
    setEditing(row)
    setDialogOpen(true)
  }

  const removePersona = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      const response = await aiPersonaApi.remove(deleteTarget.key)
      toast.success(response.message || `已删除「${deleteTarget.key}」`)
      setDeleteTarget(null)
      await load()
    } catch (deleteError) {
      toast.error(getApiErrorMessage(deleteError, '删除人格失败'))
    } finally {
      setDeleting(false)
    }
  }

  const header = (
    <AiPageHeader
      title="人格管理"
      subtitle={`共 ${personas.length} 个人格 · 群聊可用 /人格 名称 覆盖，私聊按用户生效`}
      actions={
        <>
          <Button variant="outline" onClick={() => void load(true)} disabled={refreshing}>
            <RefreshCw className={cn('h-4 w-4', refreshing && 'animate-spin')} />
            {refreshing ? '刷新中…' : '刷新'}
          </Button>
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" />
            新增人格
          </Button>
        </>
      }
    />
  )

  let content: ReactNode
  if (loading && personas.length === 0) {
    content = <LoadingBlock label="正在加载人格…" rows={4} />
  } else if (error && personas.length === 0) {
    content = <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />
  } else if (personas.length === 0) {
    content = (
      <EmptyBlock
        title="还没有人格"
        description="人格按 MaiBot 的人格特征、行为风格、回复风格三段填写，先创建一个吧。"
        icon={<span className="text-4xl">🎭</span>}
        action={
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" />
            创建第一个人格
          </Button>
        }
      />
    )
  } else {
    content = (
      <div className="space-y-4">
        {error && <ErrorBlock message={error} onRetry={() => void load(true)} retrying={refreshing} />}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {personas.map((row) => (
            <Card key={row.key} className="flex flex-col">
              <CardContent className="flex flex-1 flex-col gap-3 p-4 sm:p-5">
                <div className="flex min-w-0 items-center gap-3">
                  <div
                    className={cn(
                      'flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border text-base font-semibold',
                      row.key === defaultPersona
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground',
                    )}
                  >
                    {row.key ? row.key.slice(0, 1).toUpperCase() : '?'}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="truncate text-sm font-bold" title={row.key}>
                        {row.key}
                      </span>
                      {row.key === defaultPersona && <Badge>默认</Badge>}
                    </div>
                    <div className="mt-0.5 text-xs text-muted-foreground">
                      {row.knowledgeError ? (
                        <span className="text-amber-600 dark:text-amber-400">知识库不可用</span>
                      ) : row.knowledgeCount === null ? (
                        '知识库读取中…'
                      ) : (
                        `知识库 ${row.knowledgeCount} 条`
                      )}
                    </div>
                  </div>
                </div>

                <p className="line-clamp-4 min-h-[3.5rem] flex-1 whitespace-pre-wrap break-words text-sm leading-relaxed text-muted-foreground">
                  {personaPreview(row.desc) || '（空人格）'}
                </p>

                <div className="flex flex-wrap items-center justify-end gap-1 border-t pt-3">
                  <Button variant="ghost" size="sm" onClick={() => setKnowledgePersona(row.key)}>
                    <BookOpen className="h-3.5 w-3.5" />
                    知识库
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => openEdit(row)}>
                    <Pencil className="h-3.5 w-3.5" />
                    编辑
                  </Button>
                  {row.key !== defaultPersona && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive hover:text-destructive"
                      onClick={() => setDeleteTarget(row)}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      删除
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      </div>
    )
  }

  return (
    <PinnedPage header={header}>
      {content}

      {dialogOpen && (
        <PersonaDialog
          key={editing?.key ?? 'new-persona'}
          open
          editingKey={editing?.key ?? null}
          initialDesc={editing?.desc ?? ''}
          onOpenChange={(next) => {
            if (!next) setDialogOpen(false)
          }}
          onSaved={() => load()}
        />
      )}

      {knowledgePersona && (
        <KnowledgeDialog
          open
          persona={knowledgePersona}
          onOpenChange={(next) => {
            if (!next) setKnowledgePersona(null)
          }}
          onCountChange={(key, count) => {
            setPersonas((prev) =>
              prev.map((row) =>
                row.key === key ? { ...row, knowledgeCount: count, knowledgeError: null } : row,
              ),
            )
          }}
        />
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(next) => {
          if (!next) setDeleteTarget(null)
        }}
        title="删除人格"
        description={`确认删除人格「${deleteTarget?.key ?? ''}」？仅删除人格文件，知识库记录与聊天记忆不会自动删除。`}
        confirmLabel="删除"
        destructive
        loading={deleting}
        onConfirm={() => void removePersona()}
      />
    </PinnedPage>
  )
}
