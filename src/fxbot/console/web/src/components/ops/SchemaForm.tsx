import { useMemo } from 'react'

import { Separator } from '@/components/ui/separator'
import { cn } from '@/lib/utils'
import type { SchemaItem } from '@/lib/api/ops'
import { SchemaField } from './SchemaField'
import { getPath, schemaIsWide, setPath, type ConfigObject } from './schema'

const COLUMN_CLASS: Record<number, string> = {
  1: 'grid-cols-1',
  2: 'grid-cols-1 sm:grid-cols-2',
  3: 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3',
  4: 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-4',
}

interface SchemaFormProps {
  schemas: SchemaItem[]
  values: ConfigObject
  onChange: (values: ConfigObject) => void
  columns?: 1 | 2 | 3 | 4
  disabled?: boolean
  className?: string
}

interface SchemaGroup {
  title?: string
  schemas: SchemaItem[]
}

/** 按 Divider 分组渲染 schema 字段；值路径使用点号嵌套。 */
export function SchemaForm({
  schemas,
  values,
  onChange,
  columns = 2,
  disabled,
  className,
}: SchemaFormProps) {
  const groups = useMemo<SchemaGroup[]>(() => {
    const result: SchemaGroup[] = []
    let current: SchemaGroup = { schemas: [] }
    for (const schema of schemas) {
      if (schema.component === 'Divider') {
        if (current.schemas.length > 0) result.push(current)
        current = { title: schema.label, schemas: [] }
        continue
      }
      current.schemas.push(schema)
    }
    if (current.schemas.length > 0) result.push(current)
    return result
  }, [schemas])

  return (
    <div className={cn('space-y-4', className)}>
      {groups.map((group, index) => (
        <div key={group.title ?? index} className="space-y-3">
          {group.title && (
            <div className="flex items-center gap-3 pt-1">
              <h4 className="shrink-0 text-sm font-semibold text-foreground">{group.title}</h4>
              <Separator className="flex-1" />
            </div>
          )}
          <div className={cn('grid gap-4', COLUMN_CLASS[columns] ?? COLUMN_CLASS[2])}>
            {group.schemas.map((schema) => {
              if (!schema.field) return null
              const value = getPath(values, schema.field)
              return (
                <SchemaField
                  key={schema.field}
                  schema={schema}
                  value={value}
                  values={values}
                  disabled={disabled}
                  onChange={(next) => onChange(setPath(values, schema.field as string, next))}
                  className={schemaIsWide(schema, value) ? 'col-span-full' : undefined}
                />
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}
