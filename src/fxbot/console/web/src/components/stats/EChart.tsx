import { useEffect, useRef } from 'react'
import ReactECharts, { type EChartsOption } from 'echarts-for-react'

import { cn } from '@/lib/utils'

interface EChartProps {
  option: EChartsOption
  height?: number
  className?: string
  ariaLabel?: string
}

/**
 * ECharts 包装：统一高度、禁用合并旧配置，并在容器尺寸变化时重算。
 * 侧栏折叠不会触发 window resize，因此需要 ResizeObserver。
 */
export function EChart({ option, height = 260, className, ariaLabel }: EChartProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<ReactECharts | null>(null)

  useEffect(() => {
    const element = wrapperRef.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => {
      chartRef.current?.getEchartsInstance().resize()
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  return (
    <div ref={wrapperRef} className={cn('w-full', className)} role="img" aria-label={ariaLabel}>
      <ReactECharts
        ref={chartRef}
        option={option}
        notMerge
        lazyUpdate
        style={{ height, width: '100%' }}
        opts={{ renderer: 'canvas' }}
      />
    </div>
  )
}
