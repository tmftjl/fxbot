// Adapted from gsuid_hub Dashboard (GPL-3.0); see LICENSE.
export function collectCommandKeysFromTriggerRows(
  rows: Array<Record<string, unknown>>,
  idKeys: readonly string[] = ['group', 'user'],
): string[] {
  const idSet = new Set(idKeys);
  const keys = new Set<string>();
  for (const row of rows) {
    if (!row || typeof row !== 'object') continue;
    for (const k of Object.keys(row)) {
      if (!idSet.has(k)) keys.add(k);
    }
  }
  return Array.from(keys).sort((a, b) => a.localeCompare(b, 'zh-CN'));
}

/**
 * 把 allSettled 结果降级为数组：失败的分支给空数组，成功分支原样返回。
 *
 * Dashboard 三个每日统计接口并发请求，任一失败不应连带清空其它已成功的图
 * （Promise.all 会一起 reject）。rejected 的原因走 onError 单独上报。
 */
export function unwrapSettledRows<T>(
  result: PromiseSettledResult<T[]>,
  onError?: (reason: unknown) => void,
): T[] {
  if (result.status === 'rejected') {
    onError?.(result.reason);
    return [];
  }
  return result.value ?? [];
}

/**
 * Compact metric for calendar day cells (e.g. 3M, 12.5k, 42).
 * Keeps labels short enough for 2.75rem day buttons.
 */
export function formatCompactMetric(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '0';
  const abs = Math.abs(n);
  if (abs < 1000) return String(Math.round(n));
  if (abs < 1_000_000) {
    const v = n / 1000;
    return `${v >= 100 ? Math.round(v) : Number(v.toFixed(1))}k`;
  }
  if (abs < 1_000_000_000) {
    const v = n / 1_000_000;
    return `${v >= 100 ? Math.round(v) : Number(v.toFixed(1))}M`;
  }
  const v = n / 1_000_000_000;
  return `${Number(v.toFixed(1))}B`;
}

/** Pick latest date (YYYY-MM-DD) with metric > 0; null if none. */
export function latestDateWithMetric(metrics: Record<string, number>): string | null {
  const dates = Object.keys(metrics)
    .filter((d) => (metrics[d] ?? 0) > 0)
    .sort();
  return dates.length > 0 ? dates[dates.length - 1]! : null;
}

/**
 * 补回百分号。
 *
 * 后端 `dashboard_api.py` 把 `DAU_MAU` / `DAG_MAG` 的 `%` 用 rstrip 剥掉后
 * 分别塞进 dauMauRatio / dagMagRatio（retention 那边保留原串），所以这两个字段
 * 的数值本身就是百分数，前端只差一个单位。已经带 % 的原样返回，免得补成 `20%%`。
 */
export function asPercent(value: string | number): string {
  const text = String(value).trim();
  if (!text || text === '0') return '0%';
  return text.endsWith('%') ? text : `${text}%`;
}

/** 今日真实为零时仍显示零，不能用历史非零值冒充今日读数。 */
export function sparkHeadline(_dates: string[], values: number[], _todayMD: string): string {
  return (values[values.length - 1] ?? 0).toLocaleString();
}

