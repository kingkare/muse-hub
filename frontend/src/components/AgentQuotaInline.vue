<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RefreshCw, Zap } from 'lucide-vue-next'
import { agentApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentMuseQuotaOut } from '@/types/muse'

const props = defineProps<{ agentId: number; enabled?: boolean }>()
const emit = defineEmits<{ (e: 'open-detail', agentId: number): void }>()
const quota = ref<AgentMuseQuotaOut | null>(null)
const loading = ref(false)
const error = ref('')

const hasTopup = computed(() => (quota.value?.topup_total ?? 0) > 0)
const remainingPercent = computed(() => {
  const used = quota.value?.percent_used
  return typeof used === 'number' ? Math.max(0, Math.round((100 - used) * 10) / 10) : null
})
const usageTone = computed(() => {
  const value = quota.value?.percent_used ?? 0
  if (value >= 90) return 'text-[#F54A45]'
  if (value >= 70) return 'text-[#D46B08]'
  return 'text-[#237804]'
})

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    quota.value = await agentApi.getMuseQuota(props.agentId)
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '额度读取失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (props.enabled !== false) load()
})
</script>

<template>
  <div class="rounded-lg border border-[#E4E7EE] bg-[#F8FAFF] px-2.5 py-2 text-[11px]">
    <div class="flex items-center justify-between gap-2">
      <span class="inline-flex items-center gap-1 text-[#3370FF] font-medium">
        <Zap class="w-3 h-3" />Muse 额度
      </span>
      <div class="flex items-center gap-2">
        <button title="刷新额度" :disabled="loading" class="text-[#8F959E] hover:text-[#3370FF] disabled:opacity-50" @click="load">
          <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': loading }" />
        </button>
        <button class="text-[#3370FF] hover:underline" @click="emit('open-detail', agentId)">详情</button>
      </div>
    </div>
    <div v-if="loading" class="mt-1 text-[#8F959E]">读取中...</div>
    <div v-else-if="error" class="mt-1 flex items-center justify-between gap-2 text-[#D46B08]">
      <span class="truncate">{{ error }}</span>
      <button class="shrink-0 underline" @click="load">重试</button>
    </div>
    <template v-else-if="quota">
      <div class="mt-1 flex items-center justify-between gap-2 text-[#1F2329]">
        <span>{{ quota.usage_row_label || quota.tier_name || '当前套餐' }}</span>
        <span class="font-mono font-semibold" :class="usageTone">{{ quota.usage_row_value_label || '已使用 0%' }}</span>
      </div>
      <div v-if="remainingPercent !== null" class="mt-0.5 text-[#646A73]">本周剩余 <span class="font-mono">{{ remainingPercent }}%</span></div>
      <div v-if="quota.status_subtitle" class="mt-0.5 text-[#8F959E]">{{ quota.status_subtitle }}</div>
      <div v-if="hasTopup" class="mt-1 flex items-center justify-between gap-2 border-t border-[#EBEDF0] pt-1 text-[#646A73]">
        <span>{{ quota.topup_row_label || '额外额度' }}</span>
        <span class="font-mono">{{ quota.topup_row_value_label }}</span>
      </div>
    </template>
  </div>
</template>
