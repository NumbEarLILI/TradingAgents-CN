/** 单股分析和基金分析是并列页签，用路由切换，不共用一次下单。 */

export type AnalysisMode = 'single' | 'fund'

export const ANALYSIS_MODE_PATH: Record<AnalysisMode, string> = {
  single: '/analysis/single',
  fund: '/analysis/fund',
}

export function analysisModeFromPath(path: string): AnalysisMode | null {
  if (path === ANALYSIS_MODE_PATH.single || path.startsWith(`${ANALYSIS_MODE_PATH.single}/`)) return 'single'
  if (path === ANALYSIS_MODE_PATH.fund || path.startsWith(`${ANALYSIS_MODE_PATH.fund}/`)) return 'fund'
  return null
}
