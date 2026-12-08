<template>
  <div class="fund-analysis">
    <div class="page-header">
      <div class="header-content">
        <AnalysisModeTabs />
        <h1 class="page-title">基金分析</h1>
        <el-alert type="warning" :closable="false" show-icon>
          <template #title>
            <span>本次分析用于学习场外基金的公开资料、费率和净值表现，不作为投资建议，也不会在这里下单。</span>
          </template>
        </el-alert>
        <p class="page-description">查询一只国内场外基金。申购和赎回仍在模拟交易页单独确认。</p>
      </div>
    </div>

    <el-card shadow="hover">
      <el-form inline @submit.prevent>
        <el-form-item label="基金代码">
          <el-input v-model="form.code" placeholder="例如 008888" style="width: 160px" />
        </el-form-item>
        <el-form-item label="申购金额">
          <el-input-number v-model="form.amount" :min="0.01" :precision="2" :step="100" />
          <span class="unit">元，只用于估算份额</span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="lookup">查询分析</el-button>
        </el-form-item>
      </el-form>

      <div v-loading="loading">
        <FundResearchResult v-if="analysis?.quote" :analysis="analysis" />
        <el-empty v-else-if="!loading" description="输入基金代码后查询。场内 ETF 请用单股分析。" :image-size="72" />
      </div>

      <div v-if="analysis?.quote" class="paper-link">
        <el-button link type="primary" @click="openPaper">去模拟交易查看申购</el-button>
        <span>跳转后仍需再点一次，这里的查询不会申购。</span>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { paperApi } from '@/api/paper'
import AnalysisModeTabs from '@/components/Analysis/AnalysisModeTabs.vue'
import FundResearchResult from './FundResearchResult.vue'

const route = useRoute()
const router = useRouter()
const form = ref({ code: '008888', amount: 1000 })
const analysis = ref<any | null>(null)
const loading = ref(false)

function queryCode() {
  const raw = route.query.fund || route.query.code
  return raw ? String(raw) : ''
}

async function lookup() {
  const code = form.value.code.trim()
  const amount = Number(form.value.amount)
  if (!code || !(amount > 0)) {
    ElMessage.warning('请输入基金代码和申购金额')
    return
  }
  loading.value = true
  try {
    const res = await paperApi.getOtcFund(code, { amount })
    if (!res.success || res.data?.order_placed) {
      analysis.value = null
      ElMessage.error(res.data?.order_placed ? '查询不应下单，已中止' : (res.message || '基金查询失败'))
      return
    }
    analysis.value = res.data
  } catch (error: any) {
    analysis.value = null
    ElMessage.error(error?.message || '基金查询失败')
  } finally {
    loading.value = false
  }
}

function openPaper() {
  router.push({
    path: '/paper',
    query: { fund: form.value.code.trim(), amount: String(form.value.amount) },
  })
}

onMounted(() => {
  const code = queryCode()
  const amount = Number(route.query.amount)
  if (code) form.value.code = code
  if (amount > 0) form.value.amount = amount
  if (code) lookup()
})
</script>

<style scoped>
.fund-analysis { padding: 24px; }
.page-header { margin-bottom: 16px; }
.header-content {
  background: var(--el-bg-color);
  padding: 24px;
  border-radius: 16px;
}
.page-title { margin: 8px 0 12px; font-size: 28px; }
.page-description { margin: 12px 0 0; color: #64748b; }
.unit { margin-left: 8px; color: #909399; }
.paper-link { display: flex; align-items: center; gap: 8px; margin-top: 12px; color: #909399; font-size: 13px; }
</style>
