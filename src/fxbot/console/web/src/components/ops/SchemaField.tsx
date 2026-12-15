import type { ReactNode } from 'react'

import { ConfigField, type ConfigValue } from '@/components/config'
import { FieldHelp } from '@/components/config/FieldHelp'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'
import type { SchemaItem } from '@/lib/api/ops'
import { KeyedFormField } from './KeyedFormField'
import { ListFormField } from './ListFormField'
import { emptySchemaValue, propString, schemaDefaultValue, schemaHelp, schemaToField } from './schema'
import {
  ArrayInputField,
  ChatPromptsField,
  ChatTargetField,
  PlatformSelectField,
  TimeRangeField,
} from './SpecialFields'

interface SchemaFieldProps {
  schema: SchemaItem
  value: unknown
  values?: Record<string, unknown>
  onChange: (value: unknown) => void
  disabled?: boolean
  className?: string
}

function FieldShell({
  schema,
  help,
  className,
  children,
}: {
  schema: SchemaItem
  help?: string
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-1.5', className)}>
      <div className="flex min-w-0 items-center gap-1.5">
        <Label className="min-w-0 truncate text-muted-foreground">{schema.label}</Label>
        {schema.required && <span className="shrink-0 text-destructive">*</span>}
        {help && <FieldHelp text={help} />}
      </div>
      {children}
    </div>
  )
}

/** 把后端配置 schema 的一条字段渲染成受控编辑器。 */
export function SchemaField({ schema, value, values, onChange, disabled, className }: SchemaFieldProps) {
  const help = schemaHelp(schema)

  if (schema.component === 'GListForm') {
    const props = schema.componentProps
    const schemas = Array.isArray(props?.schemas) ? (props.schemas as SchemaItem[]) : []
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <ListFormField
          schemas={schemas}
          value={value === undefined || value === null ? schemaDefaultValue(schema) : value}
          onChange={onChange}
          titleField={propString(props, 'titleField')}
          addLabel={propString(props, 'addLabel') ?? '添加'}
          disabled={disabled}
        />
      </FieldShell>
    )
  }

  if (schema.component === 'GSubForm') {
    const props = schema.componentProps
    const schemas = Array.isArray(props?.schemas) ? (props.schemas as SchemaItem[]) : []
    const modalProps =
      props?.modalProps && typeof props.modalProps === 'object'
        ? (props.modalProps as Record<string, unknown>)
        : undefined
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <KeyedFormField
          schemas={schemas}
          value={value === undefined || value === null ? schemaDefaultValue(schema) : value}
          onChange={onChange}
          keyField={propString(props, 'keyField') ?? '_key'}
          title={propString(modalProps, 'title') ?? schema.label}
          disabled={disabled}
        />
      </FieldShell>
    )
  }

  if (schema.component === 'GPlatformSelect') {
    const props = schema.componentProps
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <PlatformSelectField
          value={typeof value === 'string' ? value : ''}
          placeholder={propString(props, 'placeholder')}
          disabled={disabled}
          onChange={onChange}
        />
      </FieldShell>
    )
  }

  if (schema.component === 'GChatTarget') {
    const props = schema.componentProps
    const platformField = propString(props, 'platformField') ?? ''
    const typeField = propString(props, 'typeField') ?? ''
    const platform = platformField ? values?.[platformField] : ''
    const scene = typeField ? values?.[typeField] : ''
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <ChatTargetField
          value={typeof value === 'string' ? value : ''}
          platform={typeof platform === 'string' ? platform : ''}
          scene={typeof scene === 'string' ? scene : ''}
          placeholder={propString(props, 'placeholder')}
          disabled={disabled}
          onChange={onChange}
        />
      </FieldShell>
    )
  }

  if (schema.component === 'GTimeRange') {
    const props = schema.componentProps
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <TimeRangeField
          value={typeof value === 'string' ? value : ''}
          placeholder={propString(props, 'placeholder')}
          disabled={disabled}
          onChange={onChange}
        />
      </FieldShell>
    )
  }

  if (schema.component === 'GArrayInput') {
    const props = schema.componentProps
    const initial =
      value === undefined || value === null ? schemaDefaultValue(schema) : value
    const current = Array.isArray(initial) ? initial : []
    const fallback = schemaDefaultValue(schema)
    const numeric =
      current.some((item) => typeof item === 'number') ||
      (current.length === 0 && Array.isArray(fallback) && fallback.some((item) => typeof item === 'number'))
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <ArrayInputField
          value={current}
          numeric={numeric}
          placeholder={propString(props, 'placeholder')}
          disabled={disabled}
          onChange={onChange}
        />
      </FieldShell>
    )
  }

  if (schema.component === 'GChatPrompts') {
    return (
      <FieldShell schema={schema} help={help} className={className}>
        <ChatPromptsField value={value} disabled={disabled} onChange={onChange} />
      </FieldShell>
    )
  }

  const field = schemaToField(schema, value)
  if (!field) return null
  const initial = value === undefined || value === null ? emptySchemaValue(schema) : value
  return (
    <ConfigField
      field={disabled ? { ...field, disabled: true } : field}
      value={initial as ConfigValue}
      onChange={(next) => onChange(next)}
      className={className}
    />
  )
}
