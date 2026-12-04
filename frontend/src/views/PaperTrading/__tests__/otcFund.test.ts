import { describe, expect, it } from 'vitest'
import {
  annualFeeRows,
  buildNavChartOption,
  canRedeem,
  canSubscribe,
  feeSourceLabel,
  feeTierLines,
  fundMarketValue,
  holdingsView,
  performanceRows,
  profileRows,
  purchaseFeeLine,
  redeemPayload,
  showPeerSection,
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
    expect(feeSourceLabel('assumed_zero')).toBe('未按缺失费率扣费')
  })
})

describe('场外基金分析区块', () => {
  const cClass = {
    name: '华夏国证半导体芯片ETF联接C',
    share_class: 'C',
    manager: '赵宗庭',
    company: '华夏基金',
    inception_date: '2020-06-02',
    aum: '102.45亿元（截止至：2026年09月30日）',
    risk_level: null,
    benchmark: '国证半导体芯片指数收益率*95%+人民币活期存款税后利率*5%',
    tracking_target: '国证半导体芯片指数',
    fee_rate: 0,
    fee_rate_origin: 'published',
    purchase_fee_tiers: [{ condition: '适用金额不限', rate: 0, rate_text: '0.00%' }],
    redeem_fee_tiers: [
      { condition: '小于7天', rate: 0.015, short_hold: true },
      { condition: '大于等于7天', rate: 0, short_hold: false },
    ],
    management_fee_rate: 0.005,
    custody_fee_rate: 0.001,
    sales_service_fee_rate: 0.003,
    fee_gaps: [],
    performance: {
      nav_basis: '累计净值',
      nav_basis_note: '收益、回撤和波动按累计净值计算。',
      risk_window: '2020-06-02 至 2026-12-02',
      max_drawdown: -1 / 3,
      annualized_volatility: 0.2,
      volatility_method: '相邻公布净值收益率的样本标准差 × √252（按交易日年化）',
      periods: [
        { label: '近1周', available: true, return: 0.2, start_date: '2026-11-25', end_date: '2026-12-02' },
        { label: '近3年', available: false, reason: '区间不足' },
      ],
    },
    nav_series: [
      { date: '2026-11-25', nav: 1, accumulated_nav: 1 },
      { date: '2026-12-02', nav: 1.2, accumulated_nav: 1.2 },
    ],
    holdings: [{ code: '688256', name: '寒武纪', weight_pct: 0.23 }],
    holdings_as_of: '2026年3季度股票投资明细',
    asset_allocation: [{ asset: '其他', weight_pct: 93.12 }],
    allocation_as_of: '2026-09-30',
    peer: { source: 'fund_individual_achievement_xq', rows: [{ period: '近1月', rank: '111/4579' }] },
  }

  it('资料区列出经理、公司和份额类别，风险等级缺失就写未公布', () => {
    const rows = Object.fromEntries(profileRows(cClass).map((row) => [row.label, row.value]))
    expect(rows['基金经理']).toBe('赵宗庭')
    expect(rows['基金公司']).toBe('华夏基金')
    expect(rows['成立日期']).toBe('2020-06-02')
    expect(rows['规模']).toContain('102.45亿元')
    expect(rows['份额类别']).toBe('C 类')
    expect(rows['风险等级']).toBe('未公布')
    expect(rows['跟踪标的']).toBe('国证半导体芯片指数')
  })

  it('公布的 0 申购费和销售服务费不会显示成未公布或通用档位', () => {
    expect(purchaseFeeLine(cClass, { fee_rate_source: 'quote' })).toBe('0.00%（公布费率）')
    expect(annualFeeRows(cClass).find((row) => row.label === '销售服务费')?.value).toBe('0.30%/年')
    expect(feeTierLines(cClass.redeem_fee_tiers)[0]).toContain('1.50%')
    expect(feeTierLines(cClass.redeem_fee_tiers)[0]).toContain('不满 7 天')
  })

  it('没有公布申购费时明确写出通用档位，而不是 0', () => {
    expect(purchaseFeeLine({ fee_rate: null, share_class: 'C' }, { fee_rate_source: 'generic_fallback' }))
      .toContain('不是 0 费率')
    expect(annualFeeRows({}).every((row) => row.value === '未公布')).toBe(true)
  })

  it('业绩表保留区间不足，净值相同的序列只画一条累计净值', () => {
    const rows = performanceRows(cClass.performance)
    expect(rows[0]).toMatchObject({ label: '近1周', value: '+20.00%' })
    expect(rows[1].value).toBe('区间不足')
    const option = buildNavChartOption(cClass.nav_series)
    expect(option?.series).toHaveLength(1)
    expect(option?.series?.[0].name).toBe('累计净值')
    expect(option?.xAxis && 'data' in option.xAxis && option.xAxis.data).toEqual(['2026-11-25', '2026-12-02'])
    expect(buildNavChartOption([{ date: '2026-12-02', nav: 1 }])).toBeNull()
  })

  it('有持仓时展示重仓股，没有持仓时给出空状态；没有排名就不显示同类区块', () => {
    expect(holdingsView(cClass).stocks[0].name).toBe('寒武纪')
    expect(holdingsView(cClass).stocksEmpty).toBe('')
    expect(holdingsView({ holdings: [], asset_allocation: [] }).stocksEmpty).toContain('没有读到公开重仓股')
    expect(holdingsView({ holdings: [], asset_allocation: [] }).allocationEmpty).toContain('没有读到公开资产配置')
    expect(showPeerSection(cClass)).toBe(true)
    expect(showPeerSection({ peer: null })).toBe(false)
    expect(showPeerSection({})).toBe(false)
  })
})
