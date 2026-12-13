<script setup lang="ts">
import { computed } from 'vue'
import { AlertTriangle, Clock3, Coins, Gauge, RefreshCw, Zap } from 'lucide-vue-next'
import type { AgentMuseQuotaRowOut } from '@/types/muse'
import {
  formatResetCountdown,
  formatTokenAmount,
  quotaLevel,
  quotaPercent,
  quotaStatusLabel,
  remainingPercent,
} from '@/utils/quota'

const props = defineProps<{ row: AgentMuseQuotaRowOut | null; refreshing?: boolean }>()
const emit = defineEmits<{ (e: 'refresh'): void }>()

const quota = computed(() => props.row?.quota ?? null)
const used = computed(() => quotaPercent(quota.value))
const remaining = computed(() => remainingPercent(quota.value))
const level = computed(() => quotaLevel(used.value))
const planLabel = computed(() => quota.value?.tier_name || quota.value?.subscription_type || 'Muse 账号')
const planKind = computed(() => (quota.value?.is_paid ? '付费套餐' : '免费套餐'))
const resetText = computed(() => quota.value?.status_subtitle || '—')
const resetCountdown = computed(() => formatResetCountdown(quota.value?.resets_at))
const topupUsedPercent = computed(() => {
  const total = quota.value?.topup_total
  const balance = quota.value?.topup_balance
  if (!total || total <= 0 || typeof balance !== 'number') return null
  return Math.max(0, Math.round(((total - balance) / total) * 1000) / 10)
})

const ERROR_TEXT: Record<string, string> = {
  cookie_expired: 'Cookie 已失效，请在「云端登录」重新登录该 Muse',
  upstream_error: 'Muse 官方额度接口暂时不可用，请稍后重试',
}

const errorText = computed(() => {
  if (!props.row) return '请选择一个 Muse 账号'
  if (props.row.ok && quota.value) return ''
  return ERROR_TEXT[props.row.error_code || ''] || '额度读取失败，请稍后重试'
})
</script>

<template>
  <div class="h-full flex flex-col gap-3">
    <div v-if="!row" class="flex-1 flex flex-col items-center justify-center rounded-xl border border-dashed border-[#DEE0E3] bg-white text-[#8F959E] gap-2">
      <Gauge class="w-8 h-8 text-[#C9CDD4]" />
      <p class="text-sm">选择左侧账号查看额度详情</p>
    </div>

    <template v-else>
      <div class="rounded-xl bg-white border border-[#E4E7EE] p-4 shadow-[0_2px_10px_rgba(0,0,0,0.03)]">
        <div class="flex items-start justify-between gap-3">
          <div class="flex items-center gap-3 min-w-0">
            <div class="w-10 h-10 rounded-xl bg-[#3370FF] text-white text-xs font-semibold flex items-center justify-center shrink-0">
              {{ row.display_name.slice(0, 2).toUpperCase() }}
            </div>
            <div class="min-w-0">
              <div class="flex items-center gap-1.5 flex-wrap">
                <h3 class="text-sm font-semibold text-[#1F2329] truncate">{{ row.display_name }}</h3>
                <span class="px-1.5 py-0.5 rounded bg-[#EEF2FF] text-[#4338CA] text-[10px] font-medium">{{ planLabel }}</span>
              </div>
              <p class="text-[11px] text-[#8F959E] font-mono truncate">@{{ row.handle }} · {{ planKind }}</p>
            </div>
          </div>
          <span class="px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0" :class="row.ok && quota ? level.badge : 'bg-[#FEECEB] text-[#CF1322]'">
            {{ row.ok && quota ? level.text : '读取失败' }}
          </span>
        </div>

        <template v-if="quota">
        <div class="mt-4 flex items-end justify-between gap-3">
          <div>
            <div class="flex items-baseline gap-1.5">
              <span class="text-3xl font-semibold font-mono" :class="level.text === '告急' ? 'text-[#CF1322]' : level.text === '偏高' ? 'text-[#D46B08]' : 'text-[#1F2329]'">{{ used ?? '—' }}%</span>
              <span class="text-xs text-[#8F959E]">本周已用</span>
            </div>
            <p class="mt-1 text-[11px] text-[#646A73]">{{ quota?.usage_row_label || '当前套餐额度' }} · {{ quota?.usage_row_value_label || '—' }}</p>
          </div>
          <div class="text-right shrink-0">
            <p class="text-sm font-semibold" :class="level.text === '告急' ? 'text-[#CF1322]' : level.text === '偏高' ? 'text-[#D46B08]' : 'text-[#237804]'">剩余 {{ remaining ?? '—' }}%</p>
            <p class="mt-1 text-[11px] text-[#8F959E]">{{ resetCountdown || '等待官方刷新' }}</p>
          </div>
        </div>
        <div class="mt-2 h-2.5 rounded-full bg-[#F2F3F5] overflow-hidden">
          <div class="h-full rounded-full transition-all duration-500" :class="level.bar" :style="{ width: `${Math.min(100, Math.max(0, used ?? 0))}%` }" />
        </div>
        </template>
      </div>

      <div v-if="errorText" class="rounded-xl border border-[#FECACA] bg-[#FEECEB] px-3.5 py-3 text-xs text-[#CF1322] flex items-start gap-2">
        <AlertTriangle class="w-4 h-4 shrink-0 mt-0.5" />
        <div class="flex-1">
          <p>{{ errorText }}</p>
          <button class="mt-1 underline font-medium" @click="emit('refresh')">重新读取</button>
        </div>
      </div>

      <div v-if="quota" class="grid grid-cols-2 gap-2.5">
        <div class="rounded-xl border border-[#E4E7EE] bg-white p-3">
          <p class="text-[11px] text-[#8F959E] flex items-center gap-1"><Gauge class="w-3 h-3" />额度状态</p>
          <p class="mt-1.5 text-sm font-semibold text-[#1F2329]">{{ quotaStatusLabel(quota.quota_status) }}</p>
          <p class="mt-0.5 text-[10px] text-[#8F959E]">{{ quota.usage_row_value_label || '官方实时状态' }}</p>
        </div>
        <div class="rounded-xl border border-[#E4E7EE] bg-white p-3">
          <p class="text-[11px] text-[#8F959E] flex items-center gap-1"><Clock3 class="w-3 h-3" />本周重置</p>
          <p class="mt-1.5 text-sm font-semibold text-[#1F2329]">{{ resetText }}</p>
          <p class="mt-0.5 text-[10px] text-[#8F959E]">{{ resetCountdown }}</p>
        </div>
        <div class="rounded-xl border border-[#E4E7EE] bg-white p-3">
          <p class="text-[11px] text-[#8F959E] flex items-center gap-1"><Zap class="w-3 h-3" />订阅类型</p>
          <p class="mt-1.5 text-sm font-semibold text-[#1F2329]">{{ quota.subscription_type || '—' }}</p>
          <p class="mt-0.5 text-[10px] text-[#8F959E]">{{ planKind }}</p>
        </div>
        <div class="rounded-xl border border-[#E4E7EE] bg-white p-3">
          <p class="text-[11px] text-[#8F959E] flex items-center gap-1"><Coins class="w-3 h-3" />额外词元余额</p>
          <p class="mt-1.5 text-sm font-semibold text-[#1F2329]">{{ formatTokenAmount(quota.topup_balance) }}</p>
          <p class="mt-0.5 text-[10px] text-[#8F959E]">总量 {{ formatTokenAmount(quota.topup_total) }}</p>
        </div>
      </div>

      <div v-if="quota && (quota.topup_total ?? 0) > 0" class="rounded-xl border border-[#E4E7EE] bg-white p-3.5">
        <div class="flex items-center justify-between gap-2">
          <p class="text-xs font-medium text-[#1F2329]">{{ quota.topup_row_label || '额外使用额度' }}</p>
          <p class="text-[11px] font-mono text-[#646A73]">{{ topupUsedPercent ?? 0 }}% 已用</p>
        </div>
        <div class="mt-2 h-1.5 rounded-full bg-[#F2F3F5] overflow-hidden">
          <div class="h-full rounded-full bg-[#3370FF]" :style="{ width: `${Math.min(100, Math.max(0, topupUsedPercent ?? 0))}%` }" />
        </div>
        <p class="mt-1.5 text-[11px] text-[#8F959E]">{{ quota.topup_row_value_label || '暂无额外额度使用记录' }}</p>
      </div>

      <div class="mt-auto flex items-center justify-between gap-2 pt-1 text-[11px] text-[#8F959E] flex-wrap">
        <span>数据来自 Muse 官方 Usage 面板，按账号实时读取</span>
        <button :disabled="refreshing" class="px-2.5 py-1.5 rounded-lg border border-[#DCE5FA] bg-white text-[#3370FF] hover:bg-[#F5F8FF] disabled:opacity-50 inline-flex items-center gap-1" @click="emit('refresh')">
          <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': refreshing }" />刷新此账号
        </button>
      </div>
    </template>
  </div>
</template>
