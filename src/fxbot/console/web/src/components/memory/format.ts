import type { AmemorixRecord } from '@/lib/api/memory'

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

export function formatEpoch(value: number | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value * 1000)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('zh-CN', { hour12: false })
}

export function formatBytes(value: number | null | undefined): string {
  const size = Number(value) || 0
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

export function formatCount(value: number | null | undefined): string {
  const number = Number(value)
  return Number.isFinite(number) ? number.toFixed(3) : '—'
}

export function prettyJson(value: unknown): string {
  if (value === undefined || value === null) return '—'
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

export interface TenantParts {
  scene: string
  platform: string
  target: string
}

export function tenantParts(tenant: string): TenantParts {
  const parts = String(tenant || '').split(':')
  const scene = parts[2] === 'group' ? '群聊' : parts[2] === 'private' ? '私聊' : '会话'
  return {
    scene,
    platform: parts[0] || '—',
    target: parts.slice(3).join(':') || tenant || '—',
  }
}

export function tenantLabel(tenant: string): string {
  if (!tenant) return '未选择会话'
  const parts = tenantParts(tenant)
  return `${parts.scene} · ${parts.platform} · ${parts.target}`
}

export function recordKey(row: Pick<AmemorixRecord, 'type' | 'id'>): string {
  return `${row.type}:${row.id}`
}

export function readFileDataUrl(file: File): Promise<string> {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(reader.error ?? new Error('读取文件失败'))
    reader.readAsDataURL(file)
  })
}

/** 去掉 data URL 前缀，供只接受纯 Base64 的接口使用。 */
export async function readFileBase64(file: File): Promise<string> {
  const dataUrl = await readFileDataUrl(file)
  const index = dataUrl.indexOf(',')
  return index >= 0 ? dataUrl.slice(index + 1) : dataUrl
}
