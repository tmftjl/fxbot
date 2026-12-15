import { useId } from 'react'
import { RotateCcw } from 'lucide-react'

import { cn } from '@/lib/utils'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { JsonField } from './JsonField'
import { FieldHelp } from './FieldHelp'
import { SecretInput } from './SecretInput'
import { TagsInput } from './TagsInput'
import {
  configValuesEqual,
  normalizeOptions,
  type ConfigFieldDefinition,
  type ConfigValue,
} from './types'

interface ConfigFieldProps {
  field: ConfigFieldDefinition
  value: ConfigValue
  onChange: (value: ConfigValue) => void
  className?: string
}

/**
 * 通用配置字段（受控）：
 * text / password / secret / number / boolean / select / multiselect / json / textarea / divider。
 * 不绑定任何具体后端接口；取值和提交由调用方负责。
 */
export function ConfigField({ field, value, onChange, className }: ConfigFieldProps) {
  const uid = useId()
  const controlId = `${uid}-${field.key}`
  const descriptionId = `${uid}-${field.key}-desc`
  const hasDescription = Boolean(field.description)

  if (field.type === 'divider') {
    return (
      <div className={cn('col-span-full', className)}>
        <div className="flex items-center gap-3 pb-1 pt-2">
          <div className="min-w-0">
            <h4 className="truncate text-sm font-semibold text-foreground">{field.label}</h4>
            {hasDescription && (
              <p className="mt-0.5 text-xs text-muted-foreground">{field.description}</p>
            )}
          </div>
          <Separator className="flex-1" />
        </div>
      </div>
    )
  }

  const canReset =
    field.defaultValue !== undefined &&
    !field.disabled &&
    !configValuesEqual(value, field.defaultValue)

  const renderControl = () => {
    switch (field.type) {
      case 'secret':
      case 'password':
        return (
          <SecretInput
            id={controlId}
            value={typeof value === 'string' ? value : ''}
            onChange={(next) => onChange(next)}
            placeholder={field.placeholder}
            disabled={field.disabled}
          />
        )

      case 'number': {
        const numericValue =
          typeof value === 'number' || typeof value === 'string' ? value : ''
        return (
          <Input
            id={controlId}
            type="number"
            inputMode="decimal"
            value={numericValue}
            min={field.min}
            max={field.max}
            step={field.step}
            placeholder={field.placeholder}
            disabled={field.disabled}
            aria-describedby={hasDescription ? descriptionId : undefined}
            onChange={(event) => {
              const raw = event.target.value
              if (raw === '') {
                onChange('')
                return
              }
              const parsed = Number(raw)
              onChange(Number.isNaN(parsed) ? '' : parsed)
            }}
          />
        )
      }

      case 'boolean':
        return (
          <div className="flex h-9 items-center">
            <Switch
              id={controlId}
              checked={Boolean(value)}
              disabled={field.disabled}
              onCheckedChange={(checked) => onChange(checked)}
              aria-describedby={hasDescription ? descriptionId : undefined}
            />
          </div>
        )

      case 'select': {
        const options = normalizeOptions(field.options)
        const current = typeof value === 'string' ? value : ''
        return (
          <Select
            value={current}
            disabled={field.disabled}
            onValueChange={(next) => onChange(next)}
          >
            <SelectTrigger id={controlId} aria-describedby={hasDescription ? descriptionId : undefined}>
              <SelectValue placeholder={field.placeholder ?? '请选择'} />
            </SelectTrigger>
            <SelectContent>
              {options
                .filter((option) => option.value !== '')
                .map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        )
      }

      case 'multiselect': {
        const current = Array.isArray(value)
          ? value.filter((item): item is string => typeof item === 'string')
          : []
        return (
          <TagsInput
            value={current}
            onChange={(next) => onChange(next)}
            options={field.options}
            placeholder={field.placeholder}
            disabled={field.disabled}
          />
        )
      }

      case 'json':
        return (
          <JsonField
            value={value}
            onChange={onChange}
            placeholder={field.placeholder}
            disabled={field.disabled}
            rows={field.rows}
            describedBy={hasDescription ? descriptionId : undefined}
          />
        )

      case 'textarea':
        return (
          <Textarea
            id={controlId}
            value={typeof value === 'string' ? value : ''}
            rows={field.rows ?? 4}
            placeholder={field.placeholder}
            disabled={field.disabled}
            aria-describedby={hasDescription ? descriptionId : undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        )

      case 'text':
      default:
        return (
          <Input
            id={controlId}
            type="text"
            value={typeof value === 'string' || typeof value === 'number' ? value : ''}
            placeholder={field.placeholder}
            disabled={field.disabled}
            aria-describedby={hasDescription ? descriptionId : undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        )
    }
  }

  return (
    <div className={cn('flex min-w-0 flex-col gap-1.5', className)}>
      <div className="flex min-w-0 items-center gap-1.5">
        <Label htmlFor={controlId} className="min-w-0 truncate text-muted-foreground">
          {field.label}
        </Label>
        {field.required && <span className="shrink-0 text-destructive">*</span>}
        {field.description && <FieldHelp text={field.description} />}
        {(field.type === 'secret' || field.type === 'password') && (
          <span className="shrink-0 rounded-full border border-amber-500/50 bg-amber-500/5 px-1.5 text-2xs leading-4 text-amber-600 dark:text-amber-400">
            密钥
          </span>
        )}
        {canReset && (
          <button
            type="button"
            onClick={() => onChange(field.defaultValue as ConfigValue)}
            className="ml-auto inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-muted-foreground/70 transition-colors hover:bg-primary/10 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label="还原默认值"
            title="还原默认值"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
      {renderControl()}
      {hasDescription && (
        <span id={descriptionId} className="sr-only">
          {field.description}
        </span>
      )}
    </div>
  )
}
