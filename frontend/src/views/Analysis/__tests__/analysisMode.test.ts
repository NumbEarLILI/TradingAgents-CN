import { describe, expect, it } from 'vitest'
import { ANALYSIS_MODE_PATH, analysisModeFromPath } from '../analysisMode'

describe('基金分析和单股分析并列', () => {
  it('两个页签指向不同路由', () => {
    expect(ANALYSIS_MODE_PATH.single).toBe('/analysis/single')
    expect(ANALYSIS_MODE_PATH.fund).toBe('/analysis/fund')
  })

  it('当前路径决定哪个页签高亮', () => {
    expect(analysisModeFromPath('/analysis/single')).toBe('single')
    expect(analysisModeFromPath('/analysis/fund')).toBe('fund')
    expect(analysisModeFromPath('/analysis/general')).toBeNull()
    expect(analysisModeFromPath('/paper')).toBeNull()
  })
})
