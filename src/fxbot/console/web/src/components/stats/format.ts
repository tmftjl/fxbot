const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'] as const

const TASK_LABELS: Record<string, string> = {
  reply: '回复',
  planner: '规划',
  style: '群风格',
  extract: '抽取',
  learner: '表达学习',
  vision: '图片描述',
  memory: '长期记忆',
  utils: '通用工具',
  emoji: '表情管理',
}

const PLATFORM_LABELS: Record<string, string> = {
  onebot11: 'OneBot 11',
  onebot12: 'OneBot 12',
  qq: 'QQ 官方',
}

/** 统计指标为空时统一显示“未知”，不能把 null 当成 0。 */
export function formatMetric(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '未知'
  return value.toLocaleString('zh-CN')
}

export function formatPercent(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '未知'
  return `${(value * 100).toFixed(1)}%`
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '未知'
  if (seconds >= 1) return `${seconds.toFixed(2)} 秒`
  return `${Math.round(seconds * 1000)} 毫秒`
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes)) return '未知'
  let value = Math.max(0, bytes)
  let index = 0
  while (value >= 1024 && index < BYTE_UNITS.length - 1) {
    value /= 1024
    index += 1
  }
  return `${value.toFixed(index === 0 ? 0 : 1)} ${BYTE_UNITS[index]}`
}

export function formatSpeed(bytesPerSecond: number | null | undefined): string {
  if (bytesPerSecond == null || !Number.isFinite(bytesPerSecond)) return '未知'
  return `${formatBytes(bytesPerSecond)}/s`
}

/** TTL 为后端返回的剩余秒数；null 表示没有过期时间。 */
export function formatTtl(ttl: number | null | undefined): string {
  if (ttl == null) return '永久'
  const remaining = Math.max(0, ttl)
  if (remaining < 60) return `剩余 ${Math.ceil(remaining)} 秒`
  if (remaining < 3600) return `剩余 ${Math.ceil(remaining / 60)} 分钟`
  if (remaining < 86400) return `剩余 ${(remaining / 3600).toFixed(1)} 小时`
  return `剩余 ${(remaining / 86400).toFixed(1)} 天`
}

/** 统计与缓存时间统一按 Unix 秒解释，展示为北京时间。 */
export function formatDateTime(timestamp: number | null | undefined): string {
  if (timestamp == null || !Number.isFinite(timestamp)) return '未知'
  const date = new Date(timestamp * 1000)
  if (Number.isNaN(date.getTime())) return '未知'
  return date.toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export function formatUptime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '未知'
  const total = Math.max(0, Math.floor(seconds))
  const days = Math.floor(total / 86400)
  const hours = Math.floor((total % 86400) / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  if (days > 0) return `${days} 天 ${hours} 小时`
  if (hours > 0) return `${hours} 小时 ${minutes} 分`
  if (minutes > 0) return `${minutes} 分钟`
  return `${total} 秒`
}

/** 本地日期 YYYY-MM-DD，用于统计日期筛选。 */
export function localDay(offsetDays = 0): string {
  const date = new Date()
  date.setDate(date.getDate() + offsetDays)
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

/** 从 ISO 到期时间计算自然日差；无法解析时返回 null。 */
export function daysUntil(value: string | null | undefined): number | null {
  if (!value) return null
  const end = new Date(value)
  if (Number.isNaN(end.getTime())) return null
  const start = new Date()
  start.setHours(0, 0, 0, 0)
  end.setHours(0, 0, 0, 0)
  return Math.round((end.getTime() - start.getTime()) / 86400000)
}

export function taskLabel(task: string): string {
  return TASK_LABELS[task] || task
}

export function platformLabel(platform: string): string {
  return PLATFORM_LABELS[platform] || platform || '未知平台'
}

export function kindLabel(kind: string): string {
  if (kind === 'group') return '群聊'
  if (kind === 'private') return '私聊'
  return '未区分'
}
