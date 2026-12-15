import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'
import { ConfigField } from './ConfigField'
import type { ConfigFieldDefinition, ConfigValue } from './types'

const COLUMN_CLASS: Record<number, string> = {
  1: 'grid-cols-1',
  2: 'grid-cols-1 sm:grid-cols-2',
  3: 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3',
  4: 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-4',
}

interface ConfigFormProps {
  fields: ConfigFieldDefinition[]
  values: Record<string, ConfigValue>
  onChange: (key: string, value: ConfigValue) => void
  columns?: 1 | 2 | 3 | 4
  title?: string
  description?: string
  footer?: ReactNode
  className?: string
}

/** 受控配置表单：字段定义 + values 快照 + 单一 onChange，不绑定保存接口。 */
export function ConfigForm({
  fields,
  values,
  onChange,
  columns = 2,
  title,
  description,
  footer,
  className,
}: ConfigFormProps) {
  return (
    <div className={cn('space-y-4', className)}>
      {(title || description) && (
        <div className="space-y-1">
          {title && <h3 className="text-base font-semibold">{title}</h3>}
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
        </div>
      )}
      <div className={cn('grid gap-4', COLUMN_CLASS[columns] ?? COLUMN_CLASS[2])}>
        {fields.map((field) => (
          <ConfigField
            key={field.key}
            field={field}
            value={values[field.key] ?? ''}
            onChange={(next) => onChange(field.key, next)}
            className={field.type === 'divider' ? 'col-span-full' : undefined}
          />
        ))}
      </div>
      {footer}
    </div>
  )
}

interface ConfigGridProps {
  columns?: 1 | 2 | 3 | 4
  className?: string
  children: ReactNode
}

/** 只负责网格排版的容器，供页面混排自定义控件与 ConfigField。 */
export function ConfigGrid({ columns = 2, className, children }: ConfigGridProps) {
  return <div className={cn('grid gap-4', COLUMN_CLASS[columns] ?? COLUMN_CLASS[2], className)}>{children}</div>
}
