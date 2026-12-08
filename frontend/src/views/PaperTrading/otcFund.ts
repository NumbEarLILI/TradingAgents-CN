/** 模拟交易页上场外基金的查询、申购和赎回规则。查询本身不会生成委托。 */

export interface OtcMoneyPosition {
  market?: string
  instrument_type?: string
  market_value?: number | null
  last_price?: number | null
  quantity?: number | null
}

export interface SubscribeRequestInput {
  code: string
  amount: number
  confirmLive?: boolean
  liveReady?: boolean
}

export interface RedeemRequestInput {
  code: string
  shares: number
  confirmLive?: boolean
  liveReady?: boolean
}

export interface FundOrderPayload {
  code: string
  confirm_live: boolean
}

export interface SubscribePayload extends FundOrderPayload {
  amount: number
}

export interface RedeemPayload extends FundOrderPayload {
  shares: number
}

function round2(value: number): number {
  return Math.round((Number(value) + Number.EPSILON) * 100) / 100
}

export function isOtcFundPosition(item: { market?: string; instrument_type?: string } | null | undefined): boolean {
  return item?.market === 'OTC_FUND' || item?.instrument_type === 'otc_fund'
}

export function fundPositions<T extends { market?: string; instrument_type?: string }>(items: T[] | null | undefined): T[] {
  return (items || []).filter(isOtcFundPosition)
}

export function fundMarketValue(items: OtcMoneyPosition[] | null | undefined): number {
  const total = fundPositions(items).reduce((sum, item) => {
    if (item.market_value != null && Number.isFinite(Number(item.market_value))) {
      return sum + Number(item.market_value)
    }
    return sum + Number(item.last_price || 0) * Number(item.quantity || 0)
  }, 0)
  return round2(total)
}

function liveConfirm(input: { confirmLive?: boolean; liveReady?: boolean }): boolean {
  return Boolean(input.liveReady && input.confirmLive)
}

export function subscribePayload(input: SubscribeRequestInput): SubscribePayload {
  return {
    code: String(input.code || '').trim(),
    amount: round2(input.amount),
    confirm_live: liveConfirm(input),
  }
}

export function redeemPayload(input: RedeemRequestInput): RedeemPayload {
  return {
    code: String(input.code || '').trim(),
    shares: round2(input.shares),
    confirm_live: liveConfirm(input),
  }
}

function sameMoney(left: number, right: number): boolean {
  return Math.abs(Number(left) - Number(right)) < 0.001
}

export function canSubscribe(
  preview: { order_placed?: boolean; quote?: { code?: string }; estimate?: { amount?: number } | null } | null | undefined,
  code: string,
  amount: number,
): boolean {
  if (!preview || preview.order_placed !== false || !preview.estimate) return false
  return String(preview.quote?.code || '') === String(code || '').trim()
    && sameMoney(Number(preview.estimate.amount), amount)
}

export function canRedeem(
  preview: { order_placed?: boolean; quote?: { code?: string }; redeem_estimate?: { code?: string; shares?: number } | null } | null | undefined,
  code: string,
  shares: number,
  available: number,
): boolean {
  if (!preview || preview.order_placed !== false || !preview.redeem_estimate) return false
  if (!(Number(shares) > 0) || Number(shares) - Number(available) > 0.001) return false
  const quoteCode = String(preview.quote?.code || preview.redeem_estimate.code || '')
  return quoteCode === String(code || '').trim()
    && sameMoney(Number(preview.redeem_estimate.shares), shares)
}

export function feeSourceLabel(source?: string | null): string {
  if (source === 'quote') return '基金行情'
  if (source === 'quote_tiers') return '费率分档'
  if (source === 'generic_fallback') return '通用股票型档位'
  if (source === 'assumed_zero') return '未按缺失费率扣费'
  return source || '-'
}

export interface NavPoint {
  date: string
  nav?: number | null
  accumulated_nav?: number | null
}

export interface FeeTierView {
  condition?: string
  rate?: number | null
  rate_text?: string | null
  flat_text?: string | null
  short_hold?: boolean
}

export interface PerformancePeriodView {
  key?: string
  label: string
  available?: boolean
  return?: number | null
  start_date?: string | null
  end_date?: string | null
  reason?: string | null
}

export interface FundPerformanceView {
  nav_basis?: string
  nav_basis_note?: string
  periods?: PerformancePeriodView[]
  max_drawdown?: number | null
  max_drawdown_peak_date?: string | null
  max_drawdown_trough_date?: string | null
  annualized_volatility?: number | null
  volatility_method?: string | null
  volatility_reason?: string | null
  risk_window?: string | null
}

export interface FundAnalysisQuote {
  name?: string
  full_name?: string | null
  fund_type?: string | null
  share_class?: string | null
  manager?: string | null
  company?: string | null
  custodian?: string | null
  inception_date?: string | null
  aum?: string | null
  risk_level?: string | null
  benchmark?: string | null
  tracking_target?: string | null
  issue_date?: string | null
  share_scale?: string | null
  dividend_since_inception?: string | null
  rating?: string | null
  rating_agency?: string | null
  investment_objective?: string | null
  investment_strategy?: string | null
  risk_profile?: string | null
  published_risk?: Array<Record<string, string | number | null>>
  profit_probability?: Array<Record<string, string | number | null>>
  dividends?: Array<Record<string, string | null>>
  bond_holdings?: Array<{ code?: string | null; name?: string | null; weight_pct?: number | null }>
  fee_rate?: number | null
  fee_rate_origin?: string | null
  purchase_fee_tiers?: FeeTierView[]
  redeem_fee_rate?: number | null
  redeem_fee_basis?: string | null
  redeem_fee_tiers?: FeeTierView[]
  management_fee_rate?: number | null
  custody_fee_rate?: number | null
  sales_service_fee_rate?: number | null
  max_redeem_fee_rate?: number | null
  fee_gaps?: string[]
  performance?: FundPerformanceView | null
  nav_series?: NavPoint[]
  holdings?: Array<{ code?: string | null; name?: string | null; weight_pct?: number | null; period?: string }>
  holdings_as_of?: string | null
  asset_allocation?: Array<{ asset?: string; weight_pct?: number | null }>
  allocation_as_of?: string | null
  industry_allocation?: Array<{ name?: string; weight_pct?: number | null; as_of?: string }>
  peer?: { source?: string; rows?: Array<{ period: string; rank: string }> } | null
  warnings?: string[]
}

export function displayText(value: unknown, missing = '未公布'): string {
  if (value == null) return missing
  const text = String(value).trim()
  if (!text || text === '-' || text === '--') return missing
  return text
}

export function formatPercent(value: number | null | undefined, signed = false): string {
  if (value == null || !Number.isFinite(Number(value))) return '未公布'
  const number = Number(value) * 100
  const body = `${Math.abs(number).toFixed(2)}%`
  if (number < 0) return `-${body}`
  if (signed && number > 0) return `+${body}`
  return body
}

export function formatAnnualFee(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(Number(value))) return '未公布'
  return `${formatPercent(value)}/年`
}

export function profileRows(quote: FundAnalysisQuote | null | undefined) {
  const fund = quote || {}
  return [
    { label: '基金经理', value: displayText(fund.manager) },
    { label: '基金公司', value: displayText(fund.company) },
    { label: '托管人', value: displayText(fund.custodian) },
    { label: '成立日期', value: displayText(fund.inception_date) },
    { label: '规模', value: displayText(fund.aum) },
    { label: '份额类别', value: fund.share_class ? `${fund.share_class} 类` : '未能判断' },
    { label: '风险等级', value: displayText(fund.risk_level) },
    { label: '业绩比较基准', value: displayText(fund.benchmark) },
    { label: '跟踪标的', value: displayText(fund.tracking_target) },
    ...extraProfileRows(fund),
  ]
}

export function extraProfileRows(quote: FundAnalysisQuote | null | undefined) {
  const fund = quote || {}
  const rows: Array<{ label: string; value: string }> = []
  if (fund.issue_date) rows.push({ label: '发行日期', value: String(fund.issue_date) })
  if (fund.share_scale) rows.push({ label: '份额规模', value: String(fund.share_scale) })
  if (fund.dividend_since_inception) rows.push({ label: '成立来分红', value: String(fund.dividend_since_inception) })
  if (fund.rating || fund.rating_agency) {
    const rating = [fund.rating, fund.rating_agency ? `（${fund.rating_agency}）` : ''].filter(Boolean).join('')
    rows.push({ label: '基金评级', value: rating })
  }
  return rows
}

export function publishedPoints(value: unknown): string {
  if (value == null || value === '' || !Number.isFinite(Number(value))) return '-'
  return `${Number(value).toFixed(2)}%`
}

export function purchaseFeeLine(
  quote: FundAnalysisQuote | null | undefined,
  estimate?: { fee_rate_source?: string | null } | null,
): string {
  if (!quote || quote.fee_rate == null || !Number.isFinite(Number(quote.fee_rate))) {
    if (estimate?.fee_rate_source === 'generic_fallback') {
      return '未公布。估算使用了通用股票型前端档位，不是公布费率，也不是 0 费率。'
    }
    return '未公布'
  }
  const origin = quote.fee_rate_origin === 'published' ? '公布费率' : '行情给出'
  return `${formatPercent(quote.fee_rate)}（${origin}）`
}

export function feeTierLines(tiers: FeeTierView[] | null | undefined): string[] {
  return (tiers || []).map((tier) => {
    const amount = tier.flat_text || (tier.rate == null ? (tier.rate_text || '未公布') : formatPercent(tier.rate))
    const penalty = tier.short_hold ? '，持有不满 7 天' : ''
    return `${tier.condition || '未注明条件'}：${amount}${penalty}`
  })
}

export function annualFeeRows(quote: FundAnalysisQuote | null | undefined) {
  const fund = quote || {}
  return [
    { label: '管理费', value: formatAnnualFee(fund.management_fee_rate) },
    { label: '托管费', value: formatAnnualFee(fund.custody_fee_rate) },
    { label: '销售服务费', value: formatAnnualFee(fund.sales_service_fee_rate) },
  ]
}

export function performanceRows(performance: FundPerformanceView | null | undefined) {
  return (performance?.periods || []).map((period) => ({
    label: period.label,
    value: period.available && period.return != null ? formatPercent(period.return, true) : (period.reason || '区间不足'),
    window: period.available && period.start_date ? `${period.start_date} → ${period.end_date || ''}` : '',
  }))
}

export function riskRows(performance: FundPerformanceView | null | undefined) {
  const window = performance?.risk_window || ''
  return {
    basis: performance?.nav_basis || '',
    note: performance?.nav_basis_note || '',
    drawdown: performance?.max_drawdown == null
      ? '样本不足'
      : `${formatPercent(performance.max_drawdown, true)}（${window}）`,
    volatility: performance?.annualized_volatility == null
      ? (performance?.volatility_reason || '样本不足')
      : `${formatPercent(performance.annualized_volatility)}（${window}）`,
    method: performance?.volatility_method || '',
  }
}

export function showPeerSection(quote: FundAnalysisQuote | null | undefined): boolean {
  return Boolean(quote?.peer?.rows?.length)
}

export function holdingsView(quote: FundAnalysisQuote | null | undefined) {
  const stocks = quote?.holdings || []
  const allocation = quote?.asset_allocation || []
  const industry = quote?.industry_allocation || []
  return {
    stocks,
    allocation,
    industry,
    stocksEmpty: stocks.length ? '' : '没有读到公开重仓股。',
    allocationEmpty: allocation.length ? '' : '没有读到公开资产配置。',
    asOf: quote?.holdings_as_of || '',
    allocationAsOf: quote?.allocation_as_of || '',
  }
}

export function buildNavChartOption(series: NavPoint[] | null | undefined) {
  const points = (series || []).filter((item) => item?.date && (item.nav != null || item.accumulated_nav != null))
  if (points.length < 2) return null
  const diverges = points.some((item) => (
    item.nav != null
    && item.accumulated_nav != null
    && Math.abs(Number(item.nav) - Number(item.accumulated_nav)) > 1e-8
  ))
  const lines: Array<{ name: string; key: 'nav' | 'accumulated_nav' }> = []
  if (points.some((item) => item.accumulated_nav != null)) {
    lines.push({ name: '累计净值', key: 'accumulated_nav' })
  }
  if (diverges || !lines.length) {
    lines.push({ name: '单位净值', key: 'nav' })
  }
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: lines.map((line) => line.name) },
    grid: { left: 48, right: 16, top: 32, bottom: 56 },
    xAxis: { type: 'category', data: points.map((item) => item.date) },
    yAxis: { type: 'value', scale: true },
    dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 8 }],
    series: lines.map((line) => ({
      name: line.name,
      type: 'line',
      showSymbol: false,
      data: points.map((item) => (item[line.key] == null ? null : Number(item[line.key]))),
    })),
  }
}
