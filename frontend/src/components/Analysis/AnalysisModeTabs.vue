<template>
  <el-tabs
    :model-value="current"
    class="analysis-mode-tabs"
    @tab-change="switchMode"
  >
    <el-tab-pane label="单股分析" name="single" />
    <el-tab-pane label="基金分析" name="fund" />
  </el-tabs>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ANALYSIS_MODE_PATH, analysisModeFromPath, type AnalysisMode } from '@/views/Analysis/analysisMode'

const route = useRoute()
const router = useRouter()
const current = computed(() => analysisModeFromPath(route.path) || 'single')

function switchMode(name: string | number) {
  const mode = String(name) as AnalysisMode
  const target = ANALYSIS_MODE_PATH[mode]
  if (!target || route.path === target) return
  router.push(target)
}
</script>

<style scoped>
.analysis-mode-tabs {
  margin-bottom: 8px;
}

.analysis-mode-tabs :deep(.el-tabs__content) {
  display: none;
}
</style>
