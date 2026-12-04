<template>
  <div id="otc-fund-desk" ref="rootEl">
  <el-card shadow="hover" class="otc-desk">
    <template #header>
      <div class="otc-hd">
        <span>场外基金分析与申赎</span>
        <span class="otc-cash">可用人民币 ¥{{ money(cash) }}</span>
      </div>
    </template>

    <el-alert type="info" :closable="false" show-icon class="otc-gap">
      查询只生成研究和估算，不会下单。模拟申购、赎回都要再点一次。默认记入当前模拟账户，不提交真实委托。
    </el-alert>

    <el-form inline class="otc-form" @submit.prevent>
      <el-form-item label="基金代码">
        <el-input
          v-model="form.code"
          placeholder="例如 000001"
          style="width: 140px"
        />
      </el-form-item>
      <el-form-item label="申购金额">
        <el-input-number
          v-model="form.amount"
          :min="0.01"
          :precision="2"
          :step="100"
        />
        <span class="otc-unit">元</span>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" plain :loading="analysisLoading" @click="lookup">查询分析</el-button>
      </el-form-item>
    </el-form>

    <div v-loading="analysisLoading">
      <template v-if="analysis?.quote">
        <el-row :gutter="16">
          <el-col :xs="24" :md="12">
            <div class="otc-block-title">基金分析</div>
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item label="名称">{{ analysis.quote.name }}（{{ analysis.quote.code }}）</el-descriptions-item>
              <el-descriptions-item label="类型">{{ analysis.quote.fund_type || '-' }}</el-descriptions-item>
              <el-descriptions-item
                v-for="row in profileRows(analysis.quote)"
                :key="row.label"
                :label="row.label"
              >{{ row.value }}</el-descriptions-item>
              <el-descriptions-item label="单位净值">
                {{ analysis.quote.nav ?? '-' }}（{{ analysis.quote.nav_date || '日期未知' }}）
              </el-descriptions-item>
              <el-descriptions-item label="累计净值">{{ analysis.quote.accumulated_nav ?? '-' }}</el-descriptions-item>
              <el-descriptions-item label="申购状态">
                {{ analysis.quote.purchase_status_raw || analysis.quote.purchase_status || '-' }}
              </el-descriptions-item>
              <el-descriptions-item label="赎回状态">{{ redeemStatusLabel(analysis.quote.redeem_status) }}</el-descriptions-item>
              <el-descriptions-item label="起购金额">{{ money(analysis.quote.min_purchase_amount) }} 元</el-descriptions-item>
              <el-descriptions-item label="申购费率">
                {{ purchaseFeeLine(analysis.quote, analysis.estimate) }}
              </el-descriptions-item>
              <el-descriptions-item label="数据来源">{{ analysis.quote.source || '-' }}</el-descriptions-item>
            </el-descriptions>
          </el-col>
          <el-col :xs="24" :md="12">
            <div class="otc-block-title">申购估算</div>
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

        <div class="otc-block-title">费率</div>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="公布的申购费">
            {{ purchaseFeeLine(analysis.quote, analysis.estimate) }}
          </el-descriptions-item>
          <el-descriptions-item v-for="row in annualFeeRows(analysis.quote)" :key="row.label" :label="row.label">
            {{ row.value }}
          </el-descriptions-item>
        </el-descriptions>
        <ul v-if="feeTierLines(analysis.quote.purchase_fee_tiers).length" class="otc-tiers">
          <li v-for="line in feeTierLines(analysis.quote.purchase_fee_tiers)" :key="line">申购 {{ line }}</li>
        </ul>
        <ul v-if="feeTierLines(analysis.quote.redeem_fee_tiers).length" class="otc-tiers">
          <li v-for="line in feeTierLines(analysis.quote.redeem_fee_tiers)" :key="line">赎回 {{ line }}</li>
        </ul>
        <p v-else-if="analysis.quote.redeem_fee_rate == null" class="otc-missing">赎回费率未公布。缺失不会被当成 0。</p>
        <ul v-if="analysis.quote.fee_gaps?.length" class="otc-warnings">
          <li v-for="gap in analysis.quote.fee_gaps" :key="gap">{{ gap }}</li>
        </ul>

        <div class="otc-block-title">业绩与风险</div>
        <p v-if="riskRows(analysis.quote.performance).note" class="otc-note">
          {{ riskRows(analysis.quote.performance).basis }}。{{ riskRows(analysis.quote.performance).note }}
        </p>
        <el-table :data="performanceRows(analysis.quote.performance)" size="small" empty-text="没有可计算的区间">
          <el-table-column prop="label" label="区间" width="120" />
          <el-table-column prop="value" label="收益" min-width="140" />
          <el-table-column prop="window" label="实际起止" min-width="180" />
        </el-table>
        <el-descriptions :column="1" border size="small" class="otc-gap">
          <el-descriptions-item label="最大回撤">{{ riskRows(analysis.quote.performance).drawdown }}</el-descriptions-item>
          <el-descriptions-item label="年化波动">{{ riskRows(analysis.quote.performance).volatility }}</el-descriptions-item>
          <el-descriptions-item v-if="riskRows(analysis.quote.performance).method" label="波动算法">
            {{ riskRows(analysis.quote.performance).method }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="otc-block-title">净值走势</div>
        <v-chart v-if="navChartOption" class="otc-chart" :option="navChartOption" autoresize />
        <el-empty v-else description="没有足够的净值序列，无法画图" :image-size="64" />

        <div class="otc-block-title">持仓与资产配置</div>
        <p v-if="holdings.asOf" class="otc-note">重仓股报告期 {{ holdings.asOf }}</p>
        <el-table v-if="holdings.stocks.length" :data="holdings.stocks" size="small">
          <el-table-column prop="code" label="代码" width="100" />
          <el-table-column prop="name" label="名称" min-width="120" />
          <el-table-column label="占净值" width="100">
            <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
          </el-table-column>
        </el-table>
        <p v-else class="otc-missing">{{ holdings.stocksEmpty }}</p>
        <p v-if="holdings.allocationAsOf" class="otc-note">资产配置 {{ holdings.allocationAsOf }}</p>
        <el-table v-if="holdings.allocation.length" :data="holdings.allocation" size="small">
          <el-table-column prop="asset" label="资产" min-width="120" />
          <el-table-column label="占比" width="100">
            <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
          </el-table-column>
        </el-table>
        <p v-else class="otc-missing">{{ holdings.allocationEmpty }}</p>
        <el-table v-if="holdings.industry.length" :data="holdings.industry" size="small">
          <el-table-column prop="name" label="行业" min-width="160" />
          <el-table-column label="占净值" width="100">
            <template #default="{ row }">{{ weightText(row.weight_pct) }}</template>
          </el-table-column>
        </el-table>

        <template v-if="showPeerSection(analysis.quote)">
          <div class="otc-block-title">同类排名</div>
          <p class="otc-note">公开排名只作参照，不替代上面按净值计算的收益。</p>
          <el-table :data="analysis.quote.peer?.rows || []" size="small">
            <el-table-column prop="period" label="区间" width="120" />
            <el-table-column prop="rank" label="同类排名" min-width="140" />
          </el-table>
        </template>

        <ul v-if="analysis.quote.warnings?.length" class="otc-warnings">
          <li v-for="(warning, index) in analysis.quote.warnings" :key="'quote-' + index">{{ warning }}</li>
        </ul>
        <ul v-if="analysis.estimate?.warnings?.length" class="otc-warnings">
          <li v-for="(warning, index) in analysis.estimate.warnings" :key="'estimate-' + index">{{ warning }}</li>
        </ul>
        <el-alert
          v-if="analysis.order_placed === false && !submittedThisEstimate"
          type="success"
          :closable="false"
          show-icon
          class="otc-gap"
          title="这是研究估算，尚未下单"
        />

        <div class="otc-actions">
          <el-checkbox
            v-if="analysis.execution?.live_ready"
            v-model="form.confirmLive"
          >我确认这是一笔真实资金申购</el-checkbox>
          <el-button type="primary" :disabled="!subscribeEnabled" :loading="submitting" @click="subscribe">
            {{ analysis.execution?.live_ready && form.confirmLive ? '确认实盘申购' : '模拟申购' }}
          </el-button>
          <span v-if="analysis.estimate && !submitting && !subscribeEnabled" class="otc-hint">金额或代码已变更，请重新查询后再申购</span>
        </div>
      </template>
    </div>

    <el-divider />

    <div class="otc-block-title">赎回持仓</div>
    <el-table :data="funds" size="small" empty-text="还没有场外基金持仓。申购确认前，份额会显示为待确认。">
      <el-table-column prop="code" label="代码" width="100" />
      <el-table-column prop="name" label="名称" min-width="120" />
      <el-table-column label="份额" width="150">
        <template #default="{ row }">
          {{ money(row.quantity) }}
          <span class="otc-hint">可用 {{ money(row.available_qty) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="净值" width="100">
        <template #default="{ row }">{{ navText(row.last_price ?? row.last_nav) }}</template>
      </el-table-column>
      <el-table-column label="市值" width="110">
        <template #default="{ row }">{{ row.market_value == null ? '-' : money(row.market_value) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="120">
        <template #default="{ row }">
          <el-button
            size="small"
            type="danger"
            link
            :disabled="Number(row.available_qty || 0) <= 0"
            @click="openRedeem(row)"
          >赎回</el-button>
          <span v-if="Number(row.available_qty || 0) <= 0" class="otc-hint">待确认</span>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="redeemForm.code" class="otc-redeem" v-loading="redeemLoading">
      <div class="otc-block-title">赎回 {{ redeemForm.name || redeemForm.code }}</div>
      <el-form inline @submit.prevent>
        <el-form-item label="赎回份额">
          <el-input-number
            v-model="redeemForm.shares"
            :min="0.01"
            :max="redeemForm.available || undefined"
            :precision="2"
            :step="1"
            @change="redeemPreview = null"
          />
          <span class="otc-unit">可用 {{ money(redeemForm.available) }}</span>
        </el-form-item>
        <el-form-item>
          <el-button plain :loading="redeemLoading" @click="estimateRedeem">估算赎回</el-button>
        </el-form-item>
      </el-form>
      <el-descriptions v-if="redeemPreview?.redeem_estimate" :column="1" border size="small">
        <el-descriptions-item label="赎回份额">{{ money(redeemPreview.redeem_estimate.shares) }}</el-descriptions-item>
        <el-descriptions-item label="单位净值">{{ redeemPreview.redeem_estimate.nav }}</el-descriptions-item>
        <el-descriptions-item label="赎回费">
          {{ money(redeemPreview.redeem_estimate.fee) }} 元（{{ feeSourceLabel(redeemPreview.redeem_estimate.fee_rate_source) }}）
        </el-descriptions-item>
        <el-descriptions-item label="估算赎回金额">{{ money(redeemPreview.redeem_estimate.gross_amount) }} 元</el-descriptions-item>
        <el-descriptions-item label="估算到账">{{ money(redeemPreview.redeem_estimate.net_amount) }} 元</el-descriptions-item>
        <el-descriptions-item label="申请日">{{ redeemPreview.redeem_estimate.application_date }}</el-descriptions-item>
        <el-descriptions-item label="确认日">{{ redeemPreview.redeem_estimate.confirm_date }}</el-descriptions-item>
      </el-descriptions>
      <ul v-if="redeemPreview?.redeem_estimate?.warnings?.length" class="otc-warnings">
        <li v-for="(warning, index) in redeemPreview.redeem_estimate.warnings" :key="index">{{ warning }}</li>
      </ul>
      <div class="otc-actions">
        <el-checkbox v-if="redeemPreview?.execution?.live_ready" v-model="redeemForm.confirmLive">
          我确认这是一笔真实资金赎回
        </el-checkbox>
        <el-button type="danger" :disabled="!redeemEnabled" :loading="redeeming" @click="submitRedeem">
          {{ redeemPreview?.execution?.live_ready && redeemForm.confirmLive ? '确认实盘赎回' : '确认赎回' }}
        </el-button>
        <span v-if="redeemPreview?.order_placed === false" class="otc-hint">估算不会下单</span>
      </div>
    </div>

    <el-alert v-if="lastOrder" type="success" :closable="false" show-icon class="otc-gap">
      <template #title>
        {{ orderSideLabel(lastOrder.side) }} {{ lastOrder.name || lastOrder.code }} 已记入模拟账户
      </template>
      <div>
        状态 {{ orderStatusLabel(lastOrder.status) }}
        <span v-if="lastOrder.side === 'subscribe'">，金额 {{ money(lastOrder.amount) }} 元，估算份额 {{ money(lastOrder.estimated_shares) }}</span>
        <span v-else>，份额 {{ money(lastOrder.quantity) }}，估算到账 {{ money(lastOrder.net_amount ?? lastOrder.amount) }} 元</span>
        ，确认日 {{ lastOrder.confirm_date || '-' }}。当前可用人民币 ¥{{ money(cash) }}。
      </div>
    </el-alert>

    <div v-if="fundOrders.length" class="otc-orders">
      <div class="otc-block-title">最近的基金委托</div>
      <el-table :data="fundOrders" size="small">
        <el-table-column label="时间" min-width="160">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="方向" width="80">
          <template #default="{ row }">{{ orderSideLabel(row.side) }}</template>
        </el-table-column>
        <el-table-column prop="code" label="代码" width="90" />
        <el-table-column label="金额/份额" min-width="140">
          <template #default="{ row }">
            <span v-if="row.side === 'subscribe'">{{ money(row.amount) }} 元</span>
            <span v-else>{{ money(row.quantity) }} 份</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">{{ orderStatusLabel(row.status) }}</template>
        </el-table-column>
      </el-table>
    </div>
  </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { paperApi } from '@/api/paper'
import { formatDateTime } from '@/utils/datetime'
import {
  annualFeeRows,
  buildNavChartOption,
  canRedeem,
  canSubscribe,
  feeSourceLabel,
  feeTierLines,
  fundPositions,
  holdingsView,
  isOtcFundPosition,
  performanceRows,
  profileRows,
  purchaseFeeLine,
  redeemPayload,
  riskRows,
  showPeerSection,
  subscribePayload,
} from './otcFund'
import VChart from 'vue-echarts'
import { use as echartsUse } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echartsUse([LineChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer])

const props = defineProps<{
  cash: number
  positions: any[]
  orders: any[]
  refresh: () => Promise<void>
}>()

const emit = defineEmits<{ traded: [] }>()

const rootEl = ref<HTMLElement | null>(null)
const form = ref({ code: '000001', amount: 1000, confirmLive: false })
const analysis = ref<any | null>(null)
const analysisLoading = ref(false)
const submitting = ref(false)
const redeemForm = ref({ code: '', name: '', shares: 0, available: 0, confirmLive: false })
const redeemPreview = ref<any | null>(null)
const redeemLoading = ref(false)
const redeeming = ref(false)
const lastOrder = ref<any | null>(null)

const funds = computed(() => fundPositions(props.positions || []))
const fundOrders = computed(() => (props.orders || []).filter((item) => isOtcFundPosition(item)).slice(0, 8))
const navChartOption = computed(() => buildNavChartOption(analysis.value?.quote?.nav_series))
const holdings = computed(() => holdingsView(analysis.value?.quote))
const subscribeEnabled = computed(() => (
  !submitting.value && canSubscribe(analysis.value, form.value.code, Number(form.value.amount))
))
const submittedThisEstimate = computed(() => {
  const order = lastOrder.value
  const estimate = analysis.value?.estimate
  if (!order || order.side !== 'subscribe' || !estimate) return false
  return order.code === analysis.value?.quote?.code
    && Math.abs(Number(order.amount) - Number(estimate.amount)) < 0.001
})
const redeemEnabled = computed(() => (
  !redeeming.value && canRedeem(
    redeemPreview.value,
    redeemForm.value.code,
    Number(redeemForm.value.shares),
    Number(redeemForm.value.available),
  )
))

function money(value: number | null | undefined) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '-'
  return number.toFixed(2)
}

function navText(value: number | null | undefined) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '-'
  return number.toFixed(4)
}

function weightText(value: number | null | undefined) {
  if (value == null || !Number.isFinite(Number(value))) return '-'
  return `${Number(value).toFixed(2)}%`
}

function percent(value: number | null | undefined) {
  if (value == null || !Number.isFinite(Number(value))) return '行情未提供'
  return `${(Number(value) * 100).toFixed(2)}%`
}

function redeemStatusLabel(status?: string) {
  if (status === 'open') return '可赎回'
  if (status === 'paused') return '暂停赎回'
  if (status === 'unknown') return '未知'
  return status || '-'
}

function orderSideLabel(side?: string) {
  if (side === 'subscribe') return '申购'
  if (side === 'redeem') return '赎回'
  return side || '-'
}

function orderStatusLabel(status?: string) {
  if (status === 'pending_confirm') return '待确认'
  if (status === 'confirmed') return '已确认'
  if (status === 'accepted') return '已报'
  if (status === 'filled') return '已成交'
  return status || '-'
}

function clearAnalysis() {
  analysis.value = null
  form.value.confirmLive = false
}

function scrollIntoView() {
  rootEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function lookup() {
  const code = form.value.code.trim()
  const amount = Number(form.value.amount)
  if (!code || !(amount > 0)) {
    ElMessage.warning('请输入基金代码和申购金额')
    return
  }
  analysisLoading.value = true
  try {
    const res = await paperApi.getOtcFund(code, { amount })
    if (!res.success || res.data?.order_placed) {
      analysis.value = null
      ElMessage.error(res.data?.order_placed ? '查询不应下单，已中止' : (res.message || '基金查询失败'))
      return
    }
    analysis.value = res.data
    form.value.confirmLive = false
  } catch (error: any) {
    analysis.value = null
    ElMessage.error(error?.message || '基金查询失败')
  } finally {
    analysisLoading.value = false
  }
}

async function subscribe() {
  if (submitting.value || !canSubscribe(analysis.value, form.value.code, Number(form.value.amount))) return
  submitting.value = true
  try {
    const res = await paperApi.subscribeOtcFund(subscribePayload({
      code: form.value.code,
      amount: Number(form.value.amount),
      confirmLive: form.value.confirmLive,
      liveReady: Boolean(analysis.value?.execution?.live_ready),
    }))
    if (!res.success) {
      ElMessage.error(res.message || '申购失败')
      return
    }
    lastOrder.value = res.data?.order || null
    ElMessage.success('申购已记入模拟账户，确认日前份额不可用')
    await props.refresh()
    emit('traded')
    syncRedeemAvailability()
  } catch (error: any) {
    ElMessage.error(error?.message || '申购失败')
  } finally {
    submitting.value = false
  }
}

function syncRedeemAvailability() {
  if (!redeemForm.value.code) return
  const row = funds.value.find((item) => item.code === redeemForm.value.code)
  redeemForm.value.available = Number(row?.available_qty || 0)
  if (Number(redeemForm.value.shares) > redeemForm.value.available) {
    redeemForm.value.shares = redeemForm.value.available
    redeemPreview.value = null
  }
}

function openRedeem(row: any) {
  redeemForm.value = {
    code: row.code,
    name: row.name || '',
    shares: Number(row.available_qty || 0),
    available: Number(row.available_qty || 0),
    confirmLive: false,
  }
  redeemPreview.value = null
  if (Number(row.available_qty || 0) <= 0) {
    ElMessage.warning('确认日前可用份额为 0，还不能赎回')
  }
  scrollIntoView()
}

async function estimateRedeem() {
  const shares = Number(redeemForm.value.shares)
  if (!redeemForm.value.code || !(shares > 0)) {
    ElMessage.warning('请输入赎回份额')
    return
  }
  if (shares - Number(redeemForm.value.available) > 0.001) {
    ElMessage.warning('赎回份额不能超过可用份额')
    return
  }
  redeemLoading.value = true
  try {
    const res = await paperApi.getOtcFund(redeemForm.value.code, { shares })
    if (!res.success || res.data?.order_placed || !res.data?.redeem_estimate) {
      redeemPreview.value = null
      ElMessage.error(res.data?.order_placed ? '估算不应下单，已中止' : (res.message || '赎回估算失败'))
      return
    }
    redeemPreview.value = res.data
    redeemForm.value.confirmLive = false
  } catch (error: any) {
    redeemPreview.value = null
    ElMessage.error(error?.message || '赎回估算失败')
  } finally {
    redeemLoading.value = false
  }
}

async function submitRedeem() {
  if (redeeming.value || !canRedeem(
    redeemPreview.value,
    redeemForm.value.code,
    Number(redeemForm.value.shares),
    Number(redeemForm.value.available),
  )) return
  redeeming.value = true
  try {
    const res = await paperApi.redeemOtcFund(redeemPayload({
      code: redeemForm.value.code,
      shares: Number(redeemForm.value.shares),
      confirmLive: redeemForm.value.confirmLive,
      liveReady: Boolean(redeemPreview.value?.execution?.live_ready),
    }))
    if (!res.success) {
      ElMessage.error(res.message || '赎回失败')
      return
    }
    lastOrder.value = res.data?.order || null
    redeemPreview.value = null
    ElMessage.success('赎回已受理，确认日才回款')
    await props.refresh()
    emit('traded')
    syncRedeemAvailability()
  } catch (error: any) {
    ElMessage.error(error?.message || '赎回失败')
  } finally {
    redeeming.value = false
  }
}

async function focusFund(code?: string, amount?: number, lookupNow = false) {
  if (code) form.value.code = code
  if (amount && amount > 0) form.value.amount = amount
  if (code || amount || lookupNow) clearAnalysis()
  scrollIntoView()
  if (lookupNow) await lookup()
}

defineExpose({ focusFund, openRedeem })
</script>

<style scoped>
.otc-desk { margin-bottom: 16px; }
.otc-hd { display: flex; align-items: center; justify-content: space-between; font-weight: 600; gap: 12px; }
.otc-cash { font-weight: 500; color: #606266; font-size: 13px; }
.otc-gap { margin: 12px 0; }
.otc-form { margin-top: 12px; }
.otc-unit { margin-left: 8px; color: #909399; }
.otc-block-title { margin: 8px 0; font-weight: 600; }
.otc-warnings { margin: 8px 0 0; padding-left: 18px; color: #b88230; font-size: 12px; line-height: 1.6; }
.otc-tiers { margin: 8px 0 0; padding-left: 18px; color: #606266; font-size: 13px; line-height: 1.6; }
.otc-note { margin: 4px 0 8px; color: #909399; font-size: 12px; }
.otc-missing { margin: 4px 0 8px; color: #909399; font-size: 13px; }
.otc-chart { height: 280px; margin-bottom: 8px; }
.otc-actions { display: flex; align-items: center; gap: 12px; margin-top: 12px; flex-wrap: wrap; }
.otc-hint { margin-left: 6px; color: #909399; font-size: 12px; }
.otc-redeem { margin-top: 12px; }
.otc-orders { margin-top: 16px; }
</style>
