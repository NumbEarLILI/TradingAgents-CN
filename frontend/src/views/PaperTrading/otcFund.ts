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
  if (source === 'assumed_zero') return '按 0 估算'
  return source || '-'
}
