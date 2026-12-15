export class BackendUnreachableError extends Error {
  constructor(message = '无法连接 FxBot 后端，请检查服务和网络') {
    super(message)
    this.name = 'BackendUnreachableError'
  }
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function detailMessages(detail: unknown): string[] {
  if (!Array.isArray(detail)) return []
  const messages: string[] = []
  for (const item of detail) {
    if (item && typeof item === 'object' && 'msg' in item) {
      const message = text((item as { msg?: unknown }).msg)
      if (message) messages.push(message)
    }
  }
  return messages
}

export function getApiErrorMessage(source: unknown, fallback = '请求失败'): string {
  if (source == null) return fallback
  if (typeof source === 'string') return text(source) || fallback
  if (source instanceof Error) return text(source.message) || fallback
  if (typeof source !== 'object') return fallback

  const body = source as Record<string, unknown>
  return (
    text(body.msg) ||
    text(body.detail) ||
    detailMessages(body.detail).join('; ') ||
    text(body.message) ||
    fallback
  )
}

export function isUnreachableResponse(response: {
  status: number
  bodyIsJson: boolean
  hasBody: boolean
}): boolean {
  if (response.bodyIsJson) return false
  if (response.status === 502 || response.status === 503 || response.status === 504) return true
  return response.status >= 500 && !response.hasBody
}

export function isBackendUnreachable(source: unknown): boolean {
  if (source instanceof BackendUnreachableError || source instanceof TypeError) return true
  const message = source instanceof Error ? source.message : typeof source === 'string' ? source : ''
  return /load failed|networkerror|network request failed|err_connection/i.test(message)
}
