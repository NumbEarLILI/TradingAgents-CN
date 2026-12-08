<template>
  <div class="fund-research">
    <el-row :gutter="16">
      <el-col :xs="24" :md="12">
        <div class="fund-block-title">基金资料</div>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="名称">{{ quote.name }}（{{ quote.code }}）</el-descriptions-item>
          <el-descriptions-item label="类型">{{ quote.fund_type || '-' }}</el-descriptions-item>
          <el-descriptions-item v-for="row in profileRows(quote)" :key="row.label" :label="row.label">
            {{ row.value }}
          </el-descriptions-item>
          <el-descriptions-item label="单位净值">
            {{ quote.nav ?? '-' }}（{{ quote.nav_date || '日期未知' }}）
          </el-descriptions-item>
          <el-descriptions-item label="累计净值">{{ quote.accumulated_nav ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="申购状态">
            {{ quote.purchase_status_raw || quote.purchase_status || '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="赎回状态">{{ redeemStatusLabel(quote.redeem_status) }}</el-descriptions-item>
          <el-descriptions-item label="起购金额">{{ money(quote.min_purchase_amount) }} 元</el-descriptions-item>
          <el-descriptions-item label="申购费率">{{ purchaseFeeLine(quote, analysis.estimate) }}</el-descriptions-item>
          <el-descriptions-item label="数据来源">{{ quote.source || '-' }}</el-descriptions-item>
        </el-descriptions>
      </el-col>
      <el-col :xs="24" :md="12">
        <div class="fund-block-title">申购估算</div>
        <el-descriptions v-if="analysis.estimate" :column="1" border size="small">
          <el-descriptions-item label="申购金额">{{ money(analysis.estimate.amount) }} 元</el-descriptions-item>
          <el-descriptions-item label="申购费">
            {{ money(analysis.estimate.fee) }} 元（{{ percent(analysis.estimate.fee_rate) }}，{{ feeSourceLabel(analysis.estimate.fee_rate_source) }}）
          </el-descriptions-item>
          <el-descriptions-item label="净申购金额">{{ money(analysis.estimate.net_amount) }} 元</el-descriptions-item>
          <el-descriptions-item label="估算份额">{{ money(analysis.estimate.estimated_shares) }}</el-descriptions-item>
          <el-descriptions-item label="申请日">{{ analysis.estimate.application_date }}</el-descriptions-item>
          <el-descriptions-item label="确认日">{{ analysis.estimate.confirm_date }}</el-descriptions-item>
        </el-descriptions>
        <el-empty v-else description="填写金额后点查询分析" :image-size="64" />
      </el-col>
    </el-row>

    <template v-if="quote.investment_objective || quote.investment_strategy || quote.risk_profile">
      <div class="fund-block-title">投资说明</div>
      <p v-if="quote.investment_objective" class="fund-prose"><strong>投资目标：</strong>{{ quote.investment_objective }}</p>
      <p v-if="quote.investment_strategy" class="fund-prose"><strong>投资策略：</strong>{{ quote.investment_strategy }}</p>
      <p v-if="quote.risk_profile" class="fund-prose"><strong>风险收益特征：</strong>{{ quote.risk_profile }}</p>
    </template>

    <div class="fund-block-title">费率</div>
    <el-descriptions :column="1" border size="small">
      <el-descriptions-item label="公布的申购费">{{ purchaseFeeLine(quote, analysis.estimate) }}</el-descriptions-item>
      <el-descriptions-item v-for="row in annualFeeRows(quote)" :key="row.label" :label="row.label">
        {{ row.value }}
      </el-descriptions-item>
    </el-descriptions>
    <ul v-if="feeTierLines(quote.purchase_fee_tiers).length" class="fund-tiers">
      <li v-for="line in feeTierLines(quote.purchase_fee_tiers)" :key="line">申购 {{ line }}</li>
    </ul>
    <ul v-if="feeTierLines(quote.redeem_fee_tiers).length" class="fund-tiers">
      <li v-for="line in feeTierLines(quote.redeem_fee_tiers)" :key="'redeem-' + line">赎回 {{ line }}</li>
    </ul>
    <p v-else-if="quote.redeem_fee_rate == null" class="fund-missing">赎回费率未公布。缺失不会被当成 0。</p>
    <ul v-if="quote.fee_gaps?.length" class="fund-warnings">
      <li v-for="gap in quote.fee_gaps" :key="gap">{{ gap }}</li>
    </ul>

    <div class="fund-block-title">业绩与风险</div>
    <p v-if="risk.note" class="fund-note">{{ risk.basis }}。{{ risk.note }}</p>
    <el-table :data="performanceRows(quote.performance)" size="small" empty-text="没有可计算的区间">
      <el-table-column prop="label" label="区间" width="120" />
      <el-table-column prop="value" label="收益" min-width="140" />
      <el-table-column prop="window" label="实际起止" min-width="180" />
    </el-table>
    <el-descriptions :column="1" border size="small" class="fund-gap">
      <el-descriptions-item label="最大回撤">{{ risk.drawdown }}</el-descriptions-item>
      <el-descriptions-item label="年化波动">{{ risk.volatility }}</el-descriptions-item>
      <el-descriptions-item v-if="risk.method" label="波动算法">{{ risk.method }}</el-descriptions-item>
    </el-descriptions>

    <template v-if="quote.published_risk?.length">
      <div class="fund-block-title">公布的风险指标</div>
      <p class="fund-note">来自公开接口的区间统计，不是上面按净值序列计算的结果。</p>
      <el-table :data="quote.published_risk" size="small">
        <el-table-column prop="period" label="区间" width="100" />
        <el-table-column label="年化波动" width="110">
          <template #default="{ row }">{{ publishedPoints(row.volatility_pct) }}</template>
        </el-table-column>
        <el-table-column prop="sharpe" label="夏普" width="90" />
        <el-table-column label="最大回撤" width="110">
          <template #default="{ row }">{{ publishedPoints(row.max_drawdown_pct) }}</template>
        </el-table-column>
      </el-table>
    </template>
    <template v-if="quote.profit_probability?.length">
      <div class="fund-block-title">历史持有盈利概率</div>
      <p class="fund-note">历史任意时点买入、持有满对应时长后的统计，不是对未来收益的承诺。</p>
      <el-table :data="quote.profit_probability" size="small">
        <el-table-column prop="holding_period" label="持有时长" width="120" />
        <el-table-column label="盈利概率" width="120">
          <template #default="{ row }">{{ publishedPoints(row.profit_probability_pct) }}</template>
        </el-table-column>
        <el-table-column label="平均收益" width="120">
          <template #default="{ row }">{{ publishedPoints(row.average_return_pct) }}</template>
        </el-table-column>
      </el-table>
    </template>
    <template v-if="quote.dividends?.length">
      <div class="fund-block-title">分红</div>
      <el-table :data="quote.dividends" size="small">
        <el-table-column prop="year" label="年份" width="100" />
        <el-table-column prop="per_share" label="每份分红" min-width="140" />
        <el-table-column prop="register_date" label="权益登记日" min-width="120" />
      </el-table>
    </template>

    <div class="fund-block-title">净值走势</div>
    <v-chart v-if="navChartOption" class="fund-chart" :option="navChartOption" autoresize />
    <el-empty v-else description="没有足够的净值序列，无法画图" :image-size="64" />

    <div class="fund-block-title">持仓与资产配置</div>
    <p v-if="holdings.asOf" class="fund-note">重仓股报告期 {{ holdings.asOf }}</p>
    <el-table v-if="holdings.stocks.length" :data="holdings.stocks" size="small">
      <el-table-column prop="code" label="代码" width="100" />
      <el-table-column prop="name" label="名称" min-width="120" />
      <el-table-column label="占净值" width="100">
        <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
      </el-table-column>
    </el-table>
    <p v-else class="fund-missing">{{ holdings.stocksEmpty }}</p>
    <el-table v-if="quote.bond_holdings?.length" :data="quote.bond_holdings" size="small">
      <el-table-column prop="code" label="债券代码" width="120" />
      <el-table-column prop="name" label="债券名称" min-width="140" />
      <el-table-column label="占净值" width="100">
        <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
      </el-table-column>
    </el-table>
    <p v-if="holdings.allocationAsOf" class="fund-note">资产配置 {{ holdings.allocationAsOf }}</p>
    <el-table v-if="holdings.allocation.length" :data="holdings.allocation" size="small">
      <el-table-column prop="asset" label="资产" min-width="120" />
      <el-table-column label="占比" width="100">
        <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
      </el-table-column>
    </el-table>
    <p v-else class="fund-missing">{{ holdings.allocationEmpty }}</p>
    <el-table v-if="holdings.industry.length" :data="holdings.industry" size="small">
      <el-table-column prop="name" label="行业" min-width="160" />
      <el-table-column label="占净值" width="100">
        <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
      </el-table-column>
    </el-table>

    <template v-if="showPeerSection(quote)">
      <div class="fund-block-title">同类排名</div>
      <p class="fund-note">公开排名只作参照，不替代上面按净值计算的收益。</p>
      <el-table :data="quote.peer?.rows || []" size="small">
        <el-table-column prop="period" label="区间" width="120" />
        <el-table-column prop="rank" label="同类排名" min-width="140" />
        <el-table-column label="公布收益" width="110">
          <template #default="{ row }">{{ publishedPoints(row.published_return_pct) }}</template>
        </el-table-column>
        <el-table-column label="公布回撤" width="110">
          <template #default="{ row }">{{ publishedPoints(row.published_drawdown_pct) }}</template>
        </el-table-column>
      </el-table>
    </template>

    <ul v-if="quote.warnings?.length" class="fund-warnings">
      <li v-for="(warning, index) in quote.warnings" :key="'quote-' + index">{{ warning }}</li>
    </ul>
    <ul v-if="analysis.estimate?.warnings?.length" class="fund-warnings">
      <li v-for="(warning, index) in analysis.estimate.warnings" :key="'estimate-' + index">{{ warning }}</li>
    </ul>
    <el-alert
      v-if="analysis.order_placed === false && !ordered"
      type="success"
      :closable="false"
      show-icon
      class="fund-gap"
      title="这是研究估算，尚未下单"
    />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use as echartsUse } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import {
  annualFeeRows,
  buildNavChartOption,
  feeSourceLabel,
  feeTierLines,
  holdingsView,
  performanceRows,
  profileRows,
  publishedPoints,
  purchaseFeeLine,
  riskRows,
  showPeerSection,
} from '@/views/PaperTrading/otcFund'

echartsUse([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer])

const props = defineProps<{
  analysis: any
  ordered?: boolean
}>()

const quote = computed(() => props.analysis?.quote || {})
const navChartOption = computed(() => buildNavChartOption(quote.value?.nav_series))
const holdings = computed(() => holdingsView(quote.value))
const risk = computed(() => riskRows(quote.value?.performance))

function money(value: number | null | undefined) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '-'
  return number.toFixed(2)
}

function percent(value: number | null | undefined) {
  if (value == null || !Number.isFinite(Number(value))) return '行情未提供'
  return `${(Number(value) * 100).toFixed(2)}%`
}

function weightText(value: number | null | undefined) {
  if (value == null || !Number.isFinite(Number(value))) return '-'
  return `${Number(value).toFixed(2)}%`
}

function redeemStatusLabel(status?: string) {
  if (status === 'open') return '可赎回'
  if (status === 'paused') return '暂停赎回'
  if (status === 'unknown') return '未知'
  return status || '-'
}
</script>

<style scoped>
.fund-block-title { margin: 12px 0 8px; font-weight: 600; }
.fund-gap { margin: 12px 0; }
.fund-warnings { margin: 8px 0 0; padding-left: 18px; color: #b88230; font-size: 12px; line-height: 1.6; }
.fund-tiers { margin: 8px 0 0; padding-left: 18px; color: #606266; font-size: 13px; line-height: 1.6; }
.fund-note { margin: 4px 0 8px; color: #909399; font-size: 12px; }
.fund-missing { margin: 4px 0 8px; color: #909399; font-size: 13px; }
.fund-chart { height: 280px; margin-bottom: 8px; }
.fund-prose { margin: 0 0 8px; color: #606266; font-size: 13px; line-height: 1.7; }
</style>
