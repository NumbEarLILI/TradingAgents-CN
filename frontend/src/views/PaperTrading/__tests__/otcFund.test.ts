import { describe, expect, it } from 'vitest'
import {
  canRedeem,
  canSubscribe,
  feeSourceLabel,
  fundMarketValue,
  redeemPayload,
  subscribePayload,
} from '../otcFund'

const quote = { code: '000001', name: '华夏成长混合', nav: 1.052 }

describe('场外基金页面不会把查询当成下单', () => {
  it('模拟申购默认不带实盘确认', () => {
    expect(subscribePayload({ code: ' 000001 ', amount: 1000 })).toEqual({
      code: '000001',
      amount: 1000,
      confirm_live: false,
    })
  })

  it('实盘开关没打开时，勾选确认也不会提交真实委托', () => {
    expect(subscribePayload({
      code: '000001',
      amount: 1000,
      confirmLive: true,
      liveReady: false,
    }).confirm_live).toBe(false)
  })

  it('赎回同样只在实盘已就绪且用户确认时才带 confirm_live', () => {
    expect(redeemPayload({ code: '000001', shares: 100.126, liveReady: true, confirmLive: true })).toEqual({
      code: '000001',
      shares: 100.13,
      confirm_live: true,
    })
    expect(redeemPayload({ code: '000001', shares: 10, confirmLive: true }).confirm_live).toBe(false)
  })

  it('申购按钮只在当前代码和金额的研究估算上可用', () => {
    const preview = {
      order_placed: false,
      quote,
      estimate: { amount: 1000, estimated_shares: 936.52 },
    }
    expect(canSubscribe(preview, '000001', 1000)).toBe(true)
    expect(canSubscribe(preview, '000001', 2000)).toBe(false)
    expect(canSubscribe({ ...preview, order_placed: true }, '000001', 1000)).toBe(false)
    expect(canSubscribe({ order_placed: false, quote, estimate: null }, '000001', 1000)).toBe(false)
    expect(canSubscribe(null, '000001', 1000)).toBe(false)
  })

  it('确认日前可用份额为 0 时不能赎回', () => {
    const preview = {
      order_placed: false,
      quote,
      redeem_estimate: { code: '000001', shares: 100, net_amount: 105.2 },
    }
    expect(canRedeem(preview, '000001', 100, 0)).toBe(false)
    expect(canRedeem(preview, '000001', 100, 100)).toBe(true)
    expect(canRedeem(preview, '000001', 100.01, 100)).toBe(false)
    expect(canRedeem(preview, '000001', 50, 100)).toBe(false)
  })

  it('账户里的场外基金市值不把同代码股票算进去', () => {
    const value = fundMarketValue([
      { code: '000001', market: 'CN', instrument_type: 'stock', market_value: 8000, quantity: 100 },
      { code: '000001', market: 'OTC_FUND', instrument_type: 'otc_fund', market_value: 985.22, quantity: 936.52 },
    ])
    expect(value).toBe(985.22)
  })

  it('费率来源用页面上能看懂的说法', () => {
    expect(feeSourceLabel('quote')).toBe('基金行情')
    expect(feeSourceLabel('generic_fallback')).toBe('通用股票型档位')
    expect(feeSourceLabel('assumed_zero')).toBe('按 0 估算')
  })
})
