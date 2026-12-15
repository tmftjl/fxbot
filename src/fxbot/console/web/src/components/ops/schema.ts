import type { ConfigFieldDefinition, ConfigOption, ConfigValue } from '@/components/config'
import type { SchemaItem } from '@/lib/api/ops'

export type ConfigObject = Record<string, unknown>

export function isRecord(value: unknown): value is ConfigObject {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function schemaHelp(schema: SchemaItem): string | undefined {
  return schema.helpMessage || schema.bottomHelpMessage || undefined
}

export function propString(props: Record<string, unknown> | undefined, key: string): string | undefined {
  const value = props?.[key]
  return typeof value === 'string' ? value : undefined
}

export function propNumber(props: Record<string, unknown> | undefined, key: string): number | undefined {
  const value = props?.[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

export function getPath(source: unknown, path: string): unknown {
  let current: unknown = source
  for (const part of path.split('.')) {
    if (!isRecord(current)) return undefined
    current = current[part]
  }
  return current
}

/** 只克隆路径上的对象，数组和其他叶子值原样保留。 */
export function setPath<T extends ConfigObject>(source: T, path: string, value: unknown): T {
  const parts = path.split('.')
  const head = parts[0]
  const copy: ConfigObject = { ...source }
  if (parts.length === 1) {
    copy[head] = value
    return copy as T
  }
  const child = copy[head]
  copy[head] = setPath(isRecord(child) ? child : {}, parts.slice(1).join('.'), value)
  return copy as T
}

/** schema 声明里的默认值，优先使用后端给出的 `default`。 */
export function schemaDefaultValue(schema: SchemaItem): unknown {
  if (schema.default !== undefined) return schema.default
  const props = schema.componentProps
  if (props && props.defaultValue !== undefined) return props.defaultValue
  switch (schema.component) {
    case 'Switch':
    case 'Checkbox':
      return false
    case 'GTags':
    case 'GArrayInput':
    case 'CheckboxGroup':
    case 'GListForm':
    case 'GChatPrompts':
      return []
    case 'GSubForm':
      return {}
    case 'GPlatformSelect':
    case 'GChatTarget':
    case 'GTimeRange':
      return ''
    default:
      return undefined
  }
}

export function normalizeSchemaOptions(raw: unknown): ConfigOption[] | undefined {
  if (!Array.isArray(raw)) return undefined
  const options: ConfigOption[] = []
  for (const item of raw) {
    if (typeof item === 'string' || typeof item === 'number') {
      options.push({ value: String(item), label: String(item) })
      continue
    }
    if (isRecord(item)) {
      const value = item.value ?? item.label
      if (value === undefined || value === null) continue
      options.push({
        value: String(value),
        label: String(item.label ?? value),
      })
    }
  }
  return options
}

export function emptySchemaValue(schema: SchemaItem): unknown {
  const fallback = schemaDefaultValue(schema)
  if (fallback !== undefined) return fallback
  if (schema.component === 'InputNumber' || schema.component === 'Slider' || schema.component === 'Rate') {
    return ''
  }
  if (schema.component === 'GSubForm') return {}
  if (schema.component === 'GListForm') return []
  return ''
}

function withDefault(field: ConfigFieldDefinition, schema: SchemaItem): ConfigFieldDefinition {
  const fallback = schemaDefaultValue(schema)
  if (fallback === undefined) return field
  return { ...field, defaultValue: fallback as ConfigValue }
}

/**
 * 把后端 schema 的简单组件映射成 Shell 的 ConfigField 定义。
 * 复杂结构（GListForm/GSubForm）由 SchemaField 单独渲染，这里返回 null。
 */
export function schemaToField(schema: SchemaItem, value: unknown): ConfigFieldDefinition | null {
  const props = schema.componentProps
  const base: ConfigFieldDefinition = {
    key: schema.field ?? schema.label,
    type: 'text',
    label: schema.label,
    description: schemaHelp(schema),
    required: schema.required,
    placeholder: propString(props, 'placeholder'),
  }
  const options = normalizeSchemaOptions(props?.options)

  switch (schema.component) {
    case 'Divider':
      return { ...base, type: 'divider' }

    case 'Input':
      return withDefault({ ...base, type: 'text' }, schema)

    case 'InputPassword':
      return withDefault({ ...base, type: 'secret' }, schema)

    case 'Textarea':
      return withDefault({ ...base, type: 'textarea', rows: propNumber(props, 'rows') ?? 4 }, schema)

    case 'InputNumber':
      return withDefault(
        {
          ...base,
          type: 'number',
          min: propNumber(props, 'min'),
          max: propNumber(props, 'max'),
          step: propNumber(props, 'step'),
        },
        schema,
      )

    case 'Slider':
    case 'Rate':
      return withDefault(
        {
          ...base,
          type: 'number',
          min: propNumber(props, 'min'),
          max: propNumber(props, 'max'),
          step: propNumber(props, 'step'),
        },
        schema,
      )

    case 'Switch':
    case 'Checkbox':
      return withDefault({ ...base, type: 'boolean' }, schema)

    case 'Select': {
      if (!options || options.length === 0) return withDefault({ ...base, type: 'text' }, schema)
      if (props?.multiple === true) {
        return withDefault({ ...base, type: 'multiselect', options }, schema)
      }
      return withDefault({ ...base, type: 'select', options }, schema)
    }

    case 'RadioGroup': {
      if (!options || options.length === 0) return withDefault({ ...base, type: 'text' }, schema)
      return withDefault({ ...base, type: 'select', options }, schema)
    }

    case 'CheckboxGroup':
    case 'GTags':
    case 'GArrayInput':
      return withDefault({ ...base, type: 'multiselect', options }, schema)

    case 'ColorPicker':
    case 'DatePicker':
    case 'TimePicker':
    case 'EasyCron':
    case 'GTimeRange':
    case 'GPlatformSelect':
    case 'GChatTarget':
    case 'GSelectGroup':
    case 'GSelectFriend':
      return withDefault({ ...base, type: 'text' }, schema)

    default:
      // 未声明的组件：对象/数组走 JSON，其余按文本编辑，避免丢字段。
      if (value !== null && typeof value === 'object') {
        return withDefault({ ...base, type: 'json' }, schema)
      }
      return withDefault({ ...base, type: 'text' }, schema)
  }
}

/** 字段是否应独占整行。 */
export function schemaIsWide(schema: SchemaItem, value?: unknown): boolean {
  if (schema.component === 'Textarea' || schema.component === 'GListForm' || schema.component === 'GSubForm') {
    return true
  }
  if (schema.component === 'GChatPrompts') return true
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) return true
  return false
}

/** 选项值转显示名（列表摘要使用）。 */
export function schemaOptionLabel(schema: SchemaItem, value: unknown): string {
  if (value === null || value === undefined || value === '') return ''
  if (typeof value === 'boolean') return value ? '开' : '关'
  if (Array.isArray(value)) {
    if (value.length === 0) return ''
    if (value.every((item) => typeof item !== 'object')) return value.join('、')
    return `${value.length} 项`
  }
  if (typeof value === 'object') return ''
  const options = normalizeSchemaOptions(schema.componentProps?.options)
  const match = options?.find((option) => option.value === String(value))
  return match ? match.label : String(value)
}
