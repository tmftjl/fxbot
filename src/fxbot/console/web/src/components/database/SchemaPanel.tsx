import { AlertCircle, Database, KeyRound, Lock, Sparkles } from 'lucide-react'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

import type { DatabaseSchema, DbAction } from '@/lib/types/contracts'
import { ACTION_LABELS, isWriteAction, readonlyReason } from './helpers'

interface SchemaPanelProps {
  schema: DatabaseSchema | null
  loading: boolean
  error: string | null
}

function actionBadgeVariant(action: DbAction): 'secondary' | 'outline' {
  return isWriteAction(action) ? 'secondary' : 'outline'
}

/** 表结构：主键、可用动作与列属性。后端返回的 writable/sensitive 决定展示。 */
export function SchemaPanel({ schema, loading, error }: SchemaPanelProps) {
  if (error) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>表结构读取失败</AlertTitle>
        <AlertDescription>{error}</AlertDescription>
      </Alert>
    )
  }

  if (!schema) {
    return (
      <Card>
        <CardHeader className="py-3">
          <CardTitle className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
            <Database className="h-4 w-4" />
            表结构
          </CardTitle>
        </CardHeader>
        <CardContent className="pb-4 pt-0 text-sm text-muted-foreground">
          {loading ? '正在读取表结构…' : '选择左侧表后查看字段、主键与权限。'}
        </CardContent>
      </Card>
    )
  }

  const reason = readonlyReason(schema)
  const sensitiveCount = schema.columns.filter((column) => column.sensitive).length

  return (
    <Card>
      <CardHeader className="gap-2 py-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <CardTitle className="flex min-w-0 flex-wrap items-center gap-2 text-base">
            <Database className="h-4 w-4 shrink-0 text-muted-foreground" />
            <span className="truncate font-mono">{schema.name}</span>
            <span className="text-xs font-normal text-muted-foreground">
              {schema.columns.length} 列
              {sensitiveCount > 0 ? ` · ${sensitiveCount} 个敏感列默认脱敏` : ''}
            </span>
          </CardTitle>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <KeyRound className="h-3 w-3" />
              主键：
            </span>
            {schema.primary_key.length > 0 ? (
              schema.primary_key.map((name) => (
                <Badge key={name} variant="outline" className="font-mono">
                  {name}
                </Badge>
              ))
            ) : (
              <Badge variant="outline">无稳定主键</Badge>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {schema.actions.map((action) => (
            <Badge key={action} variant={actionBadgeVariant(action)}>
              {ACTION_LABELS[action]}
            </Badge>
          ))}
        </div>
      </CardHeader>
      <CardContent className="space-y-3 pb-4 pt-0">
        {reason && (
          <Alert variant="warning">
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>该表当前只读</AlertTitle>
            <AlertDescription>{reason}</AlertDescription>
          </Alert>
        )}
        <div className="flex max-h-36 flex-wrap gap-1.5 overflow-y-auto pr-1">
          {schema.columns.map((column) => {
            const isPrimary = schema.primary_key.includes(column.name)
            const locked = column.sensitive || (!column.writable && !column.generated)
            return (
              <div
                key={column.name}
                title={[
                  `字段：${column.name}`,
                  `类型：${column.type || 'ANY'}`,
                  column.nullable ? '允许 NULL' : 'NOT NULL',
                  column.sensitive ? '敏感列默认脱敏，页面不可编辑' : '',
                  column.generated ? '由数据库生成，页面不可写' : '',
                  column.writable ? '可写' : '只读',
                ]
                  .filter(Boolean)
                  .join('\n')}
                className={cn(
                  'flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs',
                  column.sensitive && 'border-amber-500/40 bg-amber-500/5',
                )}
              >
                <span className="truncate font-mono font-medium">{column.name}</span>
                <span className="shrink-0 text-muted-foreground">{column.type || 'ANY'}</span>
                {isPrimary && (
                  <Badge variant="secondary" className="px-1.5 py-0 text-2xs">
                    PK
                  </Badge>
                )}
                {column.sensitive && (
                  <Badge variant="outline" className="gap-0.5 px-1.5 py-0 text-2xs">
                    <Lock className="h-2.5 w-2.5" />
                    脱敏
                  </Badge>
                )}
                {column.generated && (
                  <Badge variant="outline" className="gap-0.5 px-1.5 py-0 text-2xs">
                    <Sparkles className="h-2.5 w-2.5" />
                    生成
                  </Badge>
                )}
                {locked && (
                  <Badge variant="outline" className="px-1.5 py-0 text-2xs">
                    只读
                  </Badge>
                )}
              </div>
            )
          })}
        </div>
      </CardContent>
    </Card>
  )
}
