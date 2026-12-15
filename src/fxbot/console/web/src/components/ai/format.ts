/** AI 页面共用格式化。 */

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

export function formatNumber(value: unknown, digits = 3): string {
  const number = Number(value)
  return Number.isFinite(number) ? number.toFixed(digits) : '—'
}

export function formatPercent(value: number | null | undefined): string {
  const number = Number(value)
  return Number.isFinite(number) ? `${Math.round(number * 100)}%` : '—'
}

export function asString(value: unknown): string {
  if (value === undefined || value === null) return ''
  return typeof value === 'string' ? value : String(value)
}
