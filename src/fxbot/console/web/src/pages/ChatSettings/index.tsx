import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Loader2, RefreshCw, Save } from 'lucide-react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/ai/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '@/components/ai/AsyncState'
import { AiPageHeader } from '@/components/ai/PageHeader'
import { ConfigCardForm, getPathValue, setPathValue } from '@/components/ai/configSchema'
import { UnsavedChangesGuard } from '@/components/config/UnsavedChangesGuard'
import { PinnedPage } from '@/components/layout/PinnedPage'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { ApiError, getApiErrorMessage } from '@/lib/api/client'
import { aiConfigApi, type ConfigCard, type ConfigTab } from '@/lib/api/ai'
import { cn } from '@/lib/utils'

const CATEGORY_ORDER = ['基础', '聊天', '能力', '学习', '记忆', '视觉', '消息接收', '后处理']

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

export default function ChatSettingsPage() {
  const [tab, setTab] = useState<ConfigTab | null>(null)
  const [system, setSystem] = useState<Record<string, unknown>>({})
  const [revisions, setRevisions] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [activeCategory, setActiveCategory] = useState('')
  const [activeCard, setActiveCard] = useState('')
  const [confirmReload, setConfirmReload] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    setSaveError(null)
    try {
      const [schema, config] = await Promise.all([aiConfigApi.getChatSchema(), aiConfigApi.getConfig()])
      setTab(schema)
      setSystem(config.configs.system ?? {})
      setRevisions(config.revisions)
      setDirty(false)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, '加载对话设置失败'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])


  const categoryGroups = useMemo(() => {
    const groups = new Map<string, ConfigCard[]>()
    for (const card of tab?.cards ?? []) {
      const key = card.category || '其他'
      const list = groups.get(key) ?? []
      list.push(card)
      groups.set(key, list)
    }
    const ordered = CATEGORY_ORDER.filter((key) => groups.has(key))
    const extra = [...groups.keys()].filter((key) => !CATEGORY_ORDER.includes(key))
    return [...ordered, ...extra].map((key) => ({ key, cards: groups.get(key) ?? [] }))
  }, [tab])

  useEffect(() => {
    if (categoryGroups.length === 0) {
      setActiveCategory('')
      return
    }
    if (!categoryGroups.some((group) => group.key === activeCategory)) {
      setActiveCategory(categoryGroups[0].key)
    }
  }, [categoryGroups, activeCategory])

  const currentCards = categoryGroups.find((group) => group.key === activeCategory)?.cards ?? []

  useEffect(() => {
    if (!currentCards.some((card) => card.key === activeCard)) {
      setActiveCard(currentCards[0]?.key ?? '')
    }
  }, [currentCards, activeCard])

  const currentCard = currentCards.find((card) => card.key === activeCard) ?? currentCards[0] ?? null
  const rawCardData = currentCard ? getPathValue(system, currentCard.key) : undefined
  const cardData = isRecord(rawCardData) ? rawCardData : {}

  const handleCardChange = (next: Record<string, unknown>) => {
    if (!currentCard) return
    setSystem((prev) => setPathValue(prev, currentCard.key, next))
    setDirty(true)
    setSaveError(null)
  }

  const save = async () => {
    if (saving) return
    setSaving(true)
    setSaveError(null)
    try {
      const nextRevisions = await aiConfigApi.saveSystemConfig(system, revisions)
      setRevisions((prev) => ({ ...prev, ...nextRevisions }))
      setDirty(false)
      toast.success('对话设置已保存并触发热加载')
    } catch (saveFailure) {
      const message = getApiErrorMessage(saveFailure, '保存对话设置失败')
      setSaveError(message)
      if (saveFailure instanceof ApiError && saveFailure.status === 409) {
        toast.error('配置已在其他页面被修改，草稿已保留')
      } else {
        toast.error(message)
      }
    } finally {
      setSaving(false)
    }
  }

  const reload = () => {
    if (dirty) {
      setConfirmReload(true)
      return
    }
    void load()
  }

  const header = (
    <AiPageHeader
      title="对话设置"
      subtitle={
        <span className="inline-flex flex-wrap items-center gap-2">
          <span>按分类管理聊天与回复参数，保存后立即热加载。</span>
          {dirty && <Badge variant="secondary">有未保存修改</Badge>}
        </span>
      }
      actions={
        <>
          <Button variant="outline" onClick={reload} disabled={loading || saving}>
            <RefreshCw className="h-4 w-4" />
            重新加载
          </Button>
          <Button onClick={() => void save()} disabled={!dirty || saving || loading}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? '保存中…' : '保存'}
          </Button>
        </>
      }
    />
  )

  let content: ReactNode
  if (loading) {
    content = <LoadingBlock label="正在加载对话设置…" rows={5} />
  } else if (error) {
    content = <ErrorBlock message={error} onRetry={() => void load()} retrying={loading} />
  } else if (!tab || tab.cards.length === 0) {
    content = <EmptyBlock title="暂无对话配置" description="后端没有返回 chat 配置 schema。" />
  } else {
    content = (
      <div className="space-y-4">
        {saveError && (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>{saveError}</span>
              <Button variant="outline" size="sm" onClick={() => setConfirmReload(true)}>
                载入最新配置
              </Button>
            </AlertDescription>
          </Alert>
        )}
        {saveError && (
          <p className="text-xs text-muted-foreground">
            草稿已保留。载入最新配置会丢弃当前未保存修改，请先确认需要保留的字段。
          </p>
        )}

        <div className="grid gap-4 lg:grid-cols-[200px_minmax(0,1fr)]">
          <Card className="h-fit">
            <CardContent className="space-y-1 p-2 sm:p-2">
              {categoryGroups.map((group) => (
                <button
                  key={group.key}
                  type="button"
                  onClick={() => setActiveCategory(group.key)}
                  className={cn(
                    'flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-sm transition-colors',
                    activeCategory === group.key
                      ? 'bg-primary/10 font-semibold text-primary'
                      : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground',
                  )}
                >
                  <span>{group.key}</span>
                  <span className="text-2xs text-muted-foreground">{group.cards.length}</span>
                </button>
              ))}
            </CardContent>
          </Card>

          <div className="min-w-0 space-y-4">
            {currentCards.length > 1 && (
              <TabButtonGroup
                value={activeCard}
                onValueChange={setActiveCard}
                className="w-full sm:w-auto"
                options={currentCards.map((card) => ({ value: card.key, label: card.title }))}
              />
            )}
            {currentCard ? (
              <ConfigCardForm
                card={currentCard}
                data={cardData}
                onChange={handleCardChange}
                columns={currentCard.schemas.length > 6 ? 3 : 2}
              />
            ) : (
              <EmptyBlock title="暂无卡片" description="选择一个分类查看配置。" />
            )}
          </div>
        </div>
      </div>
    )
  }

  return (
    <PinnedPage header={header}>
      <UnsavedChangesGuard dirty={dirty} />
      {content}

      <ConfirmDialog
        open={confirmReload}
        onOpenChange={setConfirmReload}
        title="载入最新配置"
        description="当前未保存的修改会被丢弃，确认载入数据库中最新版本的对话设置？"
        confirmLabel="载入"
        destructive
        onConfirm={() => {
          setConfirmReload(false)
          void load()
        }}
      />
    </PinnedPage>
  )
}
