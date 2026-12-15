import { useEffect, useRef, useState } from 'react'
import { Check, Plus, RotateCcw, Trash2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'
import type { DatabaseSchema } from '@/lib/types/contracts'
import type { DatabaseRowFilter } from '@/lib/api/database'
import { columnAffinity } from './helpers'

interface DraftFilter {
  key: number
  column: string
  operator: DatabaseRowFilter['operator']
  value: string
}

interface FilterBuilderProps {
  schema: DatabaseSchema
  value: DatabaseRowFilter[]
  onApply: (filters: DatabaseRowFilter[]) => void
  onClear: () => void
}

function operatorsFor(schema: DatabaseSchema, columnName: string): Array<DatabaseRowFilter['operator']> {
  const column = schema.columns.find((item) => item.name === columnName)
  if (!column) return ['eq', 'is_null']
  const affinity = columnAffinity(column.type)
  const operators: Array<DatabaseRowFilter['operator']> = ['eq']
  if (affinity === 'TEXT' || affinity === 'DATETIME') operators.push('contains')
  operators.push('is_null')
  return operators
}

function toDraft(filters: DatabaseRowFilter[], startKey: number): DraftFilter[] {
  return filters.map((filter, index) => ({
    key: startKey + index,
    column: filter.column,
    operator: filter.operator,
    value: filter.value === null || filter.value === undefined ? '' : String(filter.value),
  }))
}

/** 后端只接受 eq / contains / is_null；contains 仅文本与时间字段。 */
export function FilterBuilder({ schema, value, onApply, onClear }: FilterBuilderProps) {
  const nextKey = useRef(1)
  const [draft, setDraft] = useState<DraftFilter[]>(() => {
    const initial = toDraft(value, nextKey.current)
    nextKey.current += initial.length
    return initial
  })
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const next = toDraft(value, nextKey.current)
    nextKey.current += next.length
    setDraft(next)
    setError(null)
  }, [value, schema])

  const firstColumn = schema.columns[0]?.name ?? ''

  const addFilter = () => {
    if (!firstColumn) {
      setError('该表没有可筛选字段')
      return
    }
    if (draft.length >= 16) {
      setError('最多添加 16 个筛选条件')
      return
    }
    setDraft((current) => [
      ...current,
      { key: nextKey.current++, column: firstColumn, operator: 'eq', value: '' },
    ])
    setError(null)
  }

  const updateFilter = (key: number, patch: Partial<DraftFilter>) => {
    setDraft((current) =>
      current.map((filter) => {
        if (filter.key !== key) return filter
        const next = { ...filter, ...patch }
        if (patch.column !== undefined) {
          const allowed = operatorsFor(schema, patch.column)
          if (!allowed.includes(next.operator)) next.operator = 'eq'
        }
        return next
      }),
    )
    setError(null)
  }

  const removeFilter = (key: number) => {
    setDraft((current) => current.filter((filter) => filter.key !== key))
    setError(null)
  }

  const apply = () => {
    const filters: DatabaseRowFilter[] = []
    for (const filter of draft) {
      if (!filter.column) continue
      if (filter.operator !== 'is_null' && filter.value.trim() === '') {
        setError('请填写筛选值，或改用「为空」条件')
        return
      }
      filters.push(
        filter.operator === 'is_null'
          ? { column: filter.column, operator: 'is_null' }
          : { column: filter.column, operator: filter.operator, value: filter.value },
      )
    }
    setError(null)
    onApply(filters)
  }

  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-medium">筛选条件</p>
        <p className="mt-0.5 text-xs text-muted-foreground">
          条件由后端按字段类型校验；同一行的多个条件按「且」组合。
        </p>
      </div>

      {draft.length === 0 ? (
        <div className="rounded-md border border-dashed px-3 py-4 text-center text-xs text-muted-foreground">
          还没有筛选条件
        </div>
      ) : (
        <div className="space-y-2">
          {draft.map((filter) => {
            const operators = operatorsFor(schema, filter.column)
            return (
              <div key={filter.key} className="rounded-md border bg-muted/20 p-2">
                <div className="grid gap-2 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1.2fr)_auto]">
                  <Select
                    value={filter.column}
                    onValueChange={(column) => updateFilter(filter.key, { column })}
                  >
                    <SelectTrigger className="h-9 text-xs">
                      <SelectValue placeholder="字段" />
                    </SelectTrigger>
                    <SelectContent>
                      {schema.columns.map((column) => (
                        <SelectItem key={column.name} value={column.name}>
                          <span className="font-mono">{column.name}</span>
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Select
                    value={filter.operator}
                    onValueChange={(operator) =>
                      updateFilter(filter.key, {
                        operator: operator as DatabaseRowFilter['operator'],
                      })
                    }
                  >
                    <SelectTrigger className="h-9 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {operators.map((operator) => (
                        <SelectItem key={operator} value={operator}>
                          {operator === 'eq' ? '等于' : operator === 'contains' ? '包含' : '为空'}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {filter.operator === 'is_null' ? (
                    <div className="flex h-9 items-center rounded-md border border-dashed px-2 text-xs text-muted-foreground">
                      IS NULL
                    </div>
                  ) : (
                    <Input
                      className="h-9 text-xs"
                      value={filter.value}
                      placeholder="筛选值"
                      onChange={(event) =>
                        updateFilter(filter.key, { value: event.target.value })
                      }
                    />
                  )}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-9 w-9"
                    aria-label="删除筛选条件"
                    onClick={() => removeFilter(filter.key)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {error && <p className="text-xs text-destructive">{error}</p>}

      <div className={cn('flex flex-wrap items-center gap-2')}>
        <Button type="button" variant="outline" size="sm" onClick={addFilter}>
          <Plus className="h-3.5 w-3.5" />
          添加条件
        </Button>
        <div className="ml-auto flex items-center gap-2">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setDraft([])
              setError(null)
              onClear()
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            清空
          </Button>
          <Button type="button" size="sm" onClick={apply}>
            <Check className="h-3.5 w-3.5" />
            应用
          </Button>
        </div>
      </div>
    </div>
  )
}
