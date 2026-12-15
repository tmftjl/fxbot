import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncResourceState<T> {
  data: T | null
  error: unknown
  loading: boolean
}

export interface AsyncResource<T> extends AsyncResourceState<T> {
  /** 重新请求；旧请求会被取消。 */
  reload: () => void
}

/**
 * 单资源加载器：筛选条件变化时自动取消旧请求并重新加载。
 * 页面把草稿筛选转换成稳定的 deps（如 JSON 字符串）后传入。
 */
export function useAsyncResource<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[],
): AsyncResource<T> {
  const loaderRef = useRef(loader)
  loaderRef.current = loader
  const controllerRef = useRef<AbortController | null>(null)
  const [state, setState] = useState<AsyncResourceState<T>>({
    data: null,
    error: null,
    loading: true,
  })

  const run = useCallback(() => {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller
    setState({ data: null, error: null, loading: true })
    loaderRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, error: null, loading: false })
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ data: null, error, loading: false })
      },
    )
  }, [])

  useEffect(() => {
    run()
    return () => {
      controllerRef.current?.abort()
    }
    // deps 由调用方控制；loader 通过 ref 保持最新。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  return { ...state, reload: run }
}
