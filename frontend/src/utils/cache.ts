/** Aggregate includes known TTL counters and historical writes without a TTL. */
export function unknownCacheWriteTokens(total: number, short = 0, long = 0): number {
  return Math.max(0, total - short - long)
}
export function cacheWriteBreakdown(total: number, short?: number, long?: number): string {
  return `30 分钟 ${String(short ?? 0)} · 12 小时 ${String(long ?? 0)} · 未区分 ${String(unknownCacheWriteTokens(total, short, long))}`
}
