import { BackendUnreachableError, getApiErrorMessage, isUnreachableResponse } from './errors'
export { BackendUnreachableError, getApiErrorMessage, isBackendUnreachable } from './errors'

export const API_BASE = '/fxbot'
export const TOKEN_KEY = 'fxbot_console_token'
export const TOKEN_CHANGED_EVENT = 'fxbot:token-changed'
const activeRequests = new Set<AbortController>()

export interface RequestOptions {
  signal?: AbortSignal
  timeoutMs?: number
  authRedirect?: boolean
  query?: Record<string, string | number | boolean | null | undefined>
}

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown, message?: string) {
    super(message || `请求失败 (${status})`)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token: string): void {
  if (token === getToken()) return
  cancelRequests()
  localStorage.setItem(TOKEN_KEY, token)
  window.dispatchEvent(new Event(TOKEN_CHANGED_EVENT))
}

export function clearToken(): void {
  cancelRequests()
  localStorage.removeItem(TOKEN_KEY)
  window.dispatchEvent(new Event(TOKEN_CHANGED_EVENT))
  window.dispatchEvent(new Event('fxbot:unauthorized'))
}

function cancelRequests(): void {
  for (const controller of activeRequests) controller.abort()
  activeRequests.clear()
}

function requestUrl(path: string, query?: RequestOptions['query']): string {
  const url = new URL(`${API_BASE}${path}`, window.location.origin)
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, String(value))
  }
  return `${url.pathname}${url.search}`
}

export function getLoginPath(): string {
  return `${window.location.pathname}${window.location.search}#/login`
}

async function parseError(response: Response, requestToken: string, authRedirect = true): Promise<ApiError> {
  const text = await response.text()
  let detail: unknown = text
  let bodyIsJson = false
  if (text.trim()) {
    try {
      detail = JSON.parse(text)
      bodyIsJson = true
    } catch {
      // 非 JSON 的 HTTP 错误保留原文；代理错误另行分类。
    }
  }
  if (isUnreachableResponse({ status: response.status, bodyIsJson, hasBody: !!text.trim() })) {
    throw new BackendUnreachableError()
  }
  if (response.status === 401 && authRedirect && requestToken === getToken()) {
    clearToken()
    window.location.replace(getLoginPath())
  }
  return new ApiError(response.status, detail, getApiErrorMessage(detail, `请求失败 (${response.status})`))
}

async function fetchResponse(url: string, options: RequestInit): Promise<Response> {
  try {
    return await fetch(url, options)
  } catch (error) {
    if (options.signal?.aborted) throw error
    if (error instanceof TypeError) throw new BackendUnreachableError()
    throw error
  }
}

function requestScope(options: RequestOptions, defaultTimeoutMs: number) {
  const controller = new AbortController()
  const timeoutMs = options.timeoutMs ?? defaultTimeoutMs
  const timer = timeoutMs > 0
    ? window.setTimeout(() => controller.abort(new Error('请求超时')), timeoutMs)
    : 0
  const onAbort = () => controller.abort(options.signal?.reason)
  options.signal?.addEventListener('abort', onAbort, { once: true })
  if (options.signal?.aborted) onAbort()
  activeRequests.add(controller)
  return {
    signal: controller.signal,
    close() {
      if (timer) window.clearTimeout(timer)
      options.signal?.removeEventListener('abort', onAbort)
      activeRequests.delete(controller)
      controller.abort()
    },
  }
}

async function send<T>(
  method: string,
  path: string,
  body?: unknown,
  options: RequestOptions = {},
  responseType: 'json' | 'blob' = 'json',
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: responseType === 'blob' ? 'application/octet-stream, text/csv' : 'application/json',
  }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  const scope = requestScope(options, 30000)
  try {
    const response = await fetchResponse(requestUrl(path, options.query), {
      method,
      headers,
      body: payload,
      signal: scope.signal,
    })
    if (!response.ok) throw await parseError(response, token, options.authRedirect)
    if (response.status === 204) return undefined as T
    if (responseType === 'blob') return await response.blob() as T
    let result: unknown
    try {
      result = await response.json()
    } catch (error) {
      if (scope.signal.aborted) throw error
      throw new BackendUnreachableError('FxBot 后端返回了无效的 JSON 响应')
    }
    if (result && typeof result === 'object' && 'success' in result && result.success === false) {
      throw new ApiError(response.status, result, getApiErrorMessage(result, '操作失败'))
    }
    return result as T
  } finally {
    scope.close()
  }
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) => send<T>('GET', path, undefined, options),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) => send<T>('POST', path, body, options),
  put: <T>(path: string, body?: unknown, options?: RequestOptions) => send<T>('PUT', path, body, options),
  patch: <T>(path: string, body?: unknown, options?: RequestOptions) => send<T>('PATCH', path, body, options),
  delete: <T>(path: string, options?: RequestOptions) => send<T>('DELETE', path, undefined, options),
  postForm: <T>(path: string, form: FormData, options?: RequestOptions) => send<T>('POST', path, form, options),
  download: (path: string, options?: RequestOptions) => send<Blob>('GET', path, undefined, options, 'blob'),
}

export function sseUrl(path: string): string {
  return requestUrl(path, { token: getToken() })
}

export function wsUrl(path: string): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}${requestUrl(path, { token: getToken() })}`
}

export async function streamNdjson<T>(
  path: string,
  body: unknown,
  onEvent: (event: T) => void,
  signal: AbortSignal,
): Promise<void> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', Accept: 'application/x-ndjson' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const scope = requestScope({ signal }, 0)
  try {
    const response = await fetchResponse(requestUrl(path), {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      signal: scope.signal,
    })
    if (!response.ok) throw await parseError(response, token)
    if (!response.body) throw new ApiError(response.status, '', '响应没有流式内容')
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let pending = ''
    try {
      while (true) {
        const { done, value } = await reader.read()
        pending += decoder.decode(value, { stream: !done })
        const lines = pending.split('\n')
        pending = lines.pop() || ''
        for (const line of lines) {
          if (!line.trim()) continue
          onEvent(JSON.parse(line) as T)
        }
        if (done) break
      }
      if (pending.trim()) onEvent(JSON.parse(pending) as T)
    } finally {
      reader.releaseLock()
    }
  } finally {
    scope.close()
  }
}

