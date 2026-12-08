import { describe, expect, it } from 'vitest'
import { cacheWriteBreakdown, unknownCacheWriteTokens } from '@/utils/cache'

describe('cache write TTL breakdown', () => {
  it('retains historical aggregate-only writes without assigning a lifetime', () => {
    expect(cacheWriteBreakdown(123)).toBe('30 分钟 0 · 12 小时 0 · 未区分 123')
    expect(unknownCacheWriteTokens(123, 0, 0)).toBe(123)
  })
  it('does not count the inclusive aggregate twice', () => {
    expect(unknownCacheWriteTokens(100, 20, 70)).toBe(10)
    expect(unknownCacheWriteTokens(100, 30, 70)).toBe(0)
    expect(unknownCacheWriteTokens(10, 30, 70)).toBe(0)
  })
})
