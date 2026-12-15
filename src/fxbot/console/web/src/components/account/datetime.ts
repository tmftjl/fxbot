/** 会员时间统一按后端 UTC ISO 解析；无时区的 ISO 按 UTC 处理。 */
const EXPLICIT_ZONE = /(?:Z|[+-]\d{2}:?\d{2})$/i

export type DurationUnit = '天' | '月' | '年'

export function parseApiDate(value: string | null | undefined): Date | null {
  const text = String(value ?? '').trim()
  if (!text) return null
  const normalized =
    /^\d{4}-\d{2}-\d{2}T/.test(text) && !EXPLICIT_ZONE.test(text) ? `${text}Z` : text
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

const pad = (value: number) => String(value).padStart(2, '0')

export function formatDateTime(value: string | null | undefined): string {
  const date = parseApiDate(value)
  if (!date) return '-'
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`
}

export function formatDate(value: string | null | undefined): string {
  const date = parseApiDate(value)
  if (!date) return '-'
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())}`
}

/** 生成 `<input type="datetime-local">` 使用的本地时间字符串。 */
export function toLocalInput(value: string | Date | null | undefined): string {
  const date = value instanceof Date ? value : parseApiDate(value)
  if (!date || Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`
}

/** 按本地日历计算剩余天数；已过期返回负数。 */
export function daysRemaining(value: string | null | undefined): number | null {
  const date = parseApiDate(value)
  if (!date) return null
  const target = new Date(date)
  target.setHours(0, 0, 0, 0)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return Math.round((target.getTime() - today.getTime()) / 86_400_000)
}

/** 与会员服务端按月=30 天、年=365 天保持一致的预览计算。 */
export function addDuration(base: Date, value: number, unit: DurationUnit): Date {
  const next = new Date(base)
  if (unit === '天') next.setDate(next.getDate() + value)
  else if (unit === '月') next.setDate(next.getDate() + value * 30)
  else next.setDate(next.getDate() + value * 365)
  return next
}

/** `/membership/groups/{id}/extend` 直接调用领域服务，只接受英文单位。 */
export function toApiUnit(unit: DurationUnit): 'day' | 'month' | 'year' {
  if (unit === '月') return 'month'
  if (unit === '年') return 'year'
  return 'day'
}
