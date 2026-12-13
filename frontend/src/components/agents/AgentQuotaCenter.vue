<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Clock3, Coins, Gauge, RefreshCw, Users, X, Zap } from 'lucide-vue-next'
import { agentApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import AgentQuotaDetail from '@/components/agents/AgentQuotaDetail.vue'
import type { AgentMuseQuotaRowOut } from '@/types/muse'
import {
  formatResetDate,
  formatTokenAmount,
  quotaLevel,
  quotaPercent,
  remainingPercent,
} from '@/utils/quota'

const props = defineProps<{ open: boolean; initialAgentId?: number | null }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const rows = ref<AgentMuseQuotaRowOut[]>([])
const loading = ref(false)
const error = ref('')
const selectedId = ref<number | null>(null)
const refreshingId = ref<number | null>(null)
const updatedAt = ref<Date | null>(null)

const validRows = computed(() => rows.value.filter((row) => row.ok && row.quota))
const sortedRows = computed(() =>
  [...rows.value].sort((a, b) => (quotaPercent(b.quota) ?? -1) - (quotaPercent(a.quota) ?? -1)),
)
const selectedRow = computed(() => rows.value.find((row) => row.agent_id === selectedId.value) ?? null)
const averageUsed = computed(() => {
  const values = validRows.value.map((row) => quotaPercent(row.quota)).filter((value): value is number => value !== null)
  if (!values.length) return null
  return Math.round((values.reduce((sum, value) => sum + value, 0) / values.length) * 10) / 10
})
const topupBalance = computed<number | null>(() =>
  validRows.value.length
    ? validRows.value.reduce((sum, row) => sum + (row.quota?.topup_balance ?? 0), 0)
    : null,
)
const failedCount = computed(() => rows.value.filter((row) => !row.ok).length)
const nextResetDate = computed(() => {
  const timestamps = validRows.value
    .map((row) => row.quota?.resets_at)
    .filter((value): value is number => typeof value === 'number')
  return timestamps.length ? formatResetDate(Math.min(...timestamps)) : '—'
})

function rowLevel(row: AgentMuseQuotaRowOut) {
  return row.ok && row.quota
    ? quotaLevel(quotaPercent(row.quota))
    : { text: '失败', badge: 'bg-[#FEECEB] text-[#CF1322]', bar: 'bg-[#F54A45]' }
}

function rowRemaining(row: AgentMuseQuotaRowOut): string {
  const value = remainingPercent(row.quota)
  return value === null ? '—' : String(value)
}

function rowPercent(row: AgentMuseQuotaRowOut): number {
  return Math.min(100, Math.max(0, quotaPercent(row.quota) ?? 0))
}

function updateRow(agentId: number, next: AgentMuseQuotaRowOut) {
  const index = rows.value.findIndex((row) => row.agent_id === agentId)
  if (index >= 0) rows.value.splice(index, 1, next)
}

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await agentApi.listMuseQuotas()
    rows.value = data
    updatedAt.value = new Date()
    const preferred = props.initialAgentId
    selectedId.value = preferred && data.some((row) => row.agent_id === preferred)
      ? preferred
      : data.find((row) => row.ok && row.quota)?.agent_id ?? data[0]?.agent_id ?? null
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '额度总览读取失败'
  } finally {
    loading.value = false
  }
}

async function refreshOne(row: AgentMuseQuotaRowOut) {
  if (refreshingId.value !== null) return
  refreshingId.value = row.agent_id
  try {
    const quota = await agentApi.getMuseQuota(row.agent_id)
    updateRow(row.agent_id, { ...row, ok: true, error_code: null, quota })
  } catch (err) {
    const errorCode = err instanceof ApiError && err.status === 401 ? 'cookie_expired' : 'upstream_error'
    updateRow(row.agent_id, { ...row, ok: false, error_code: errorCode, quota: null })
  } finally {
    refreshingId.value = null
  }
}

function updatedLabel(): string {
  return updatedAt.value ? updatedAt.value.toLocaleTimeString('zh-CN', { hour12: false }) : '—'
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) load()
  },
  { immediate: true },
)

watch(
  () => props.initialAgentId,
  (agentId) => {
    if (props.open && agentId) selectedId.value = agentId
  },
)
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/50 flex items-center justify-center p-0 sm:p-4 z-50">
    <div class="w-full max-w-[1040px] h-[100dvh] sm:h-[88vh] rounded-none sm:rounded-xl bg-white shadow-2xl border-0 sm:border border-[#DEE0E3] flex flex-col overflow-hidden">
      <div class="px-4 py-3 border-b border-[#EBEDF0] flex items-center justify-between gap-2 shrink-0">
        <div class="flex items-center gap-2 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#EBF2FF] text-[#3370FF] flex items-center justify-center shrink-0"><Gauge class="w-4 h-4" /></div>
          <div class="min-w-0">
            <h2 class="text-[14px] font-semibold text-[#1F2329]">Muse 额度中心</h2>
            <p class="text-[11px] text-[#8F959E] truncate">官方 Usage 实时数据 · 汇总全部直连账号，点击账号查看详情</p>
          </div>
        </div>
        <button title="刷新全部" :disabled="loading" class="px-2.5 py-1.5 rounded-lg border border-[#DCE5FA] bg-white text-[#3370FF] hover:bg-[#F5F8FF] disabled:opacity-50 inline-flex items-center gap-1 text-xs" @click="load">
          <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': loading }" />刷新
        </button>
        <button class="p-1.5 rounded-md bg-[#F2F3F5] hover:bg-[#E5E6EB] text-[#646A73]" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>

      <div v-if="loading && !rows.length" class="flex-1 flex flex-col items-center justify-center text-[#8F959E] gap-2">
        <RefreshCw class="w-6 h-6 animate-spin text-[#3370FF]" />
        <p class="text-sm">正在读取全部 Muse 账号额度...</p>
      </div>
      <div v-else-if="error && !rows.length" class="flex-1 flex flex-col items-center justify-center gap-3 px-6 text-center">
        <p class="text-sm text-[#CF1322]">{{ error }}</p>
        <button class="px-3 py-1.5 rounded-lg bg-[#3370FF] text-white text-xs" @click="load">重新读取</button>
      </div>
      <template v-else>
        <div class="px-3.5 py-3 border-b border-[#EBEDF0] bg-[#FAFBFF] shrink-0">
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><Users class="w-3 h-3" />已接入账号</p>
              <p class="mt-1 text-base font-semibold text-[#1F2329]">{{ validRows.length }}<span class="text-[11px] text-[#8F959E] font-normal"> / {{ rows.length }}</span></p>
              <p v-if="failedCount" class="mt-0.5 text-[10px] text-[#CF1322]">{{ failedCount }} 个读取失败</p>
              <p v-else-if="validRows.length" class="mt-0.5 text-[10px] text-[#237804]">全部读取正常</p>
              <p v-else class="mt-0.5 text-[10px] text-[#8F959E]">暂无已登录账号</p>
            </div>
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><Zap class="w-3 h-3" />平均周用量</p>
              <p class="mt-1 text-base font-semibold text-[#1F2329]">{{ averageUsed === null ? '—' : `${averageUsed}%` }}</p>
              <p class="mt-0.5 text-[10px] text-[#8F959E]">按已读取账号计算</p>
            </div>
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><Coins class="w-3 h-3" />额外词元总余额</p>
              <p class="mt-1 text-base font-semibold text-[#1F2329]">{{ formatTokenAmount(topupBalance) }}</p>
              <p class="mt-0.5 text-[10px] text-[#8F959E]">所有账号合计</p>
            </div>
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><Clock3 class="w-3 h-3" />最近重置</p>
              <p class="mt-1 text-base font-semibold text-[#1F2329]">{{ nextResetDate }}</p>
              <p class="mt-0.5 text-[10px] text-[#8F959E]">官方周限额</p>
            </div>
          </div>
          <p v-if="error" class="mt-2 text-[11px] text-[#CF1322]">{{ error }}</p>
        </div>

        <div class="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-[310px_1fr] overflow-hidden">
          <aside class="border-b lg:border-b-0 lg:border-r border-[#EBEDF0] bg-white overflow-y-auto max-h-[38vh] lg:max-h-none">
            <div v-if="!rows.length" class="p-6 text-center text-xs text-[#8F959E]">暂无已登录的直连 Muse 账号</div>
            <button
              v-for="row in sortedRows"
              :key="row.agent_id"
              class="w-full text-left px-3 py-2.5 border-b border-[#F0F1F4] transition"
              :class="selectedId === row.agent_id ? 'bg-[#EBF2FF]' : 'hover:bg-[#FAFAFB]'"
              @click="selectedId = row.agent_id"
            >
              <div class="flex items-start gap-2.5">
                <div class="w-8 h-8 rounded-lg bg-[#3370FF] text-white text-[10px] font-semibold flex items-center justify-center shrink-0">{{ row.display_name.slice(0, 2).toUpperCase() }}</div>
                <div class="min-w-0 flex-1">
                  <div class="flex items-center justify-between gap-1.5">
                    <span class="text-xs font-semibold text-[#1F2329] truncate">{{ row.display_name }}</span>
                    <span class="px-1.5 py-0.5 rounded-full text-[10px] font-medium shrink-0" :class="rowLevel(row).badge">{{ rowLevel(row).text }}</span>
                  </div>
                  <p class="text-[10px] text-[#8F959E] font-mono truncate">@{{ row.handle }}</p>
                  <template v-if="row.quota">
                    <div class="mt-1.5 h-1.5 rounded-full bg-[#F2F3F5] overflow-hidden">
                      <div class="h-full rounded-full" :class="rowLevel(row).bar" :style="{ width: `${rowPercent(row)}%` }" />
                    </div>
                    <div class="mt-1 flex items-center justify-between text-[10px] text-[#646A73]">
                      <span>已用 {{ row.quota.percent_used ?? 0 }}%</span>
                      <span>剩余 {{ rowRemaining(row) }}%</span>
                    </div>
                  </template>
                  <p v-else class="mt-1 text-[10px] text-[#CF1322] truncate">{{ row.error_code === 'cookie_expired' ? 'Cookie 已失效，待重新登录' : '额度读取失败' }}</p>
                </div>
              </div>
            </button>
          </aside>

          <section class="overflow-y-auto bg-[#F7F8FA] p-3 sm:p-4">
            <AgentQuotaDetail :row="selectedRow" :refreshing="refreshingId === selectedRow?.agent_id" @refresh="selectedRow && refreshOne(selectedRow)" />
          </section>
        </div>

        <div class="px-4 py-2 border-t border-[#EBEDF0] bg-[#FAFAFB] flex items-center justify-between gap-2 text-[11px] text-[#8F959E] shrink-0 flex-wrap">
          <span>数据来自 muse.ai 官方 Usage 面板 · 更新于 {{ updatedLabel() }}</span>
          <span>额度为实时读数，Muse 官方可能有几分钟缓存</span>
        </div>
      </template>
    </div>
  </div>
</template>
