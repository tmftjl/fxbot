export type ConfigFieldType =
  | 'text'
  | 'password'
  | 'secret'
  | 'number'
  | 'boolean'
  | 'select'
  | 'multiselect'
  | 'json'
  | 'textarea'
  | 'divider'

export type ConfigJsonValue =
  | string
  | number
  | boolean
  | null
  | ConfigJsonValue[]
  | { [key: string]: ConfigJsonValue }

/** 配置值统一使用可 JSON 序列化的结构；数字字段在输入过程中允许空字符串。 */
export type ConfigValue = ConfigJsonValue

export interface ConfigOption {
  value: string
  label: string
}

export interface ConfigFieldDefinition {
  /** 稳定字段键，用于受控 values / onChange */
  key: string
  type: ConfigFieldType
  label: string
  /** 字段说明，显示在控件下方 */
  description?: string
  placeholder?: string
  required?: boolean
  disabled?: boolean
  /** select / multiselect 的候选值；字符串会同时作为显示名 */
  options?: Array<string | ConfigOption>
  /** number 字段范围与步长 */
  min?: number
  max?: number
  step?: number
  /** textarea 行数 */
  rows?: number
  /** 「还原默认值」使用的值 */
  defaultValue?: ConfigValue
}

export function normalizeOptions(
  options: Array<string | ConfigOption> | undefined,
): ConfigOption[] {
  if (!options) return []
  return options.map((option) =>
    typeof option === 'string' ? { value: option, label: option } : option,
  )
}

export function configValuesEqual(a: ConfigValue | undefined, b: ConfigValue | undefined): boolean {
  if (a === b) return true
  try {
    return JSON.stringify(a) === JSON.stringify(b)
  } catch {
    return false
  }
}

/** 根据字段类型给出安全的空值，供新建配置或切换类型时使用。 */
export function emptyValueForField(field: ConfigFieldDefinition): ConfigValue {
  if (field.defaultValue !== undefined) return field.defaultValue
  switch (field.type) {
    case 'boolean':
      return false
    case 'multiselect':
      return []
    case 'json':
      return {}
    default:
      return ''
  }
}
