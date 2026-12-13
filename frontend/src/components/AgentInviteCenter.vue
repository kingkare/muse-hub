<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CheckCircle2, Copy, Gift, Link2, RefreshCw, Users, X } from 'lucide-vue-next'
import { agentApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentMuseInviteOut, AgentMuseInviteRowOut } from '@/types/muse'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const rows = ref<AgentMuseInviteRowOut[]>([])
const loading = ref(false)
const error = ref('')
const busyId = ref<number | null>(null)
const copiedKey = ref('')
const updatedAt = ref<Date | null>(null)

const validRows = computed(() => rows.value.filter((row) => row.ok && row.invite))
const availableCount = computed(() => validRows.value.filter((row) => row.invite?.code).length)
const totalRemaining = computed(() =>
  validRows.value.reduce((sum, row) => sum + (row.invite?.uses_remaining ?? 0), 0),
)
const failedCount = computed(() => rows.value.filter((row) => !row.ok).length)

function stateLabel(row: AgentMuseInviteRowOut): { text: string; cls: string } {
  if (!row.ok || !row.invite) return { text: '读取失败', cls: 'bg-[#FEECEB] text-[#CF1322]' }
  if (row.invite.invite_state === 'EXHAUSTED') return { text: '已用完', cls: 'bg-[#FFF0DB] text-[#D46B08]' }
  if (row.invite.invite_state === 'NOT_ELIGIBLE') return { text: '暂不可邀请', cls: 'bg-[#F2F3F5] text-[#646A73]' }
  if (row.invite.code) return { text: '可邀请', cls: 'bg-[#E8F8E5] text-[#237804]' }
  return { text: '待生成', cls: 'bg-[#EBF2FF] text-[#3370FF]' }
}

function usagePercent(invite: AgentMuseInviteOut | null): number {
  if (!invite?.max_uses) return 0
  return Math.min(100, Math.round(((invite.use_count ?? 0) / invite.max_uses) * 100))
}

function errorText(row: AgentMuseInviteRowOut): string {
  return row.error_code === 'cookie_expired' ? 'Cookie 已失效，请重新登录该账号' : 'Muse 邀请码读取失败'
}

async function copyText(text: string | null | undefined, key: string) {
  if (!text) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      const area = document.createElement('textarea')
      area.value = text
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      document.body.removeChild(area)
    }
    copiedKey.value = key
    window.setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = ''
    }, 1600)
  } catch {
    error.value = '复制失败，请手动选择文本复制'
  }
}

function updateRow(agentId: number, next: AgentMuseInviteRowOut) {
  const index = rows.value.findIndex((row) => row.agent_id === agentId)
  if (index >= 0) rows.value.splice(index, 1, next)
}

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    rows.value = await agentApi.listMuseInvites()
    updatedAt.value = new Date()
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : '邀请码总览读取失败'
  } finally {
    loading.value = false
  }
}

async function refreshOne(row: AgentMuseInviteRowOut, generate = false) {
  if (busyId.value !== null) return
  busyId.value = row.agent_id
  error.value = ''
  try {
    const invite = generate
      ? await agentApi.generateMuseInvite(row.agent_id)
      : await agentApi.getMuseInvite(row.agent_id)
    updateRow(row.agent_id, { ...row, ok: true, error_code: null, invite })
  } catch (err) {
    const code = err instanceof ApiError && err.status === 401 ? 'cookie_expired' : 'upstream_error'
    updateRow(row.agent_id, { ...row, ok: false, error_code: code, invite: null })
    error.value = err instanceof ApiError ? err.message : 'Muse 邀请码操作失败'
  } finally {
    busyId.value = null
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
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/50 backdrop-blur-[2px] flex items-center justify-center p-0 sm:p-4 z-50 animate-fade">
    <div class="w-full max-w-[900px] h-[100dvh] sm:h-[86vh] rounded-none sm:rounded-2xl bg-white shadow-2xl border-0 sm:border border-[#DEE0E3] flex flex-col overflow-hidden animate-popover">
      <div class="px-4 py-3 border-b border-[#EBEDF0] flex items-center justify-between gap-2 shrink-0">
        <div class="flex items-center gap-2 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#E8F8E5] text-[#237804] flex items-center justify-center shrink-0"><Gift class="w-4 h-4" /></div>
          <div class="min-w-0">
            <h2 class="text-[14px] font-semibold text-[#1F2329]">Muse 原生邀请码</h2>
            <p class="text-[11px] text-[#8F959E] truncate">来自 muse.ai 官方邀请面板 · 每个直连账号独立展示</p>
          </div>
        </div>
        <button title="刷新全部" :disabled="loading" class="px-2.5 py-1.5 rounded-lg border border-[#DCE5FA] bg-white text-[#3370FF] hover:bg-[#F5F8FF] disabled:opacity-50 inline-flex items-center gap-1 text-xs" @click="load">
          <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': loading }" />刷新
        </button>
        <button class="p-1.5 rounded-md bg-[#F2F3F5] hover:bg-[#E5E6EB] text-[#646A73]" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>

      <div v-if="loading && !rows.length" class="flex-1 flex flex-col items-center justify-center text-[#8F959E] gap-2">
        <RefreshCw class="w-6 h-6 animate-spin text-[#3370FF]" />
        <p class="text-sm">正在读取全部 Muse 账号的邀请码...</p>
      </div>
      <div v-else-if="error && !rows.length" class="flex-1 flex flex-col items-center justify-center gap-3 px-6 text-center">
        <p class="text-sm text-[#CF1322]">{{ error }}</p>
        <button class="px-3 py-1.5 rounded-lg bg-[#3370FF] text-white text-xs" @click="load">重新读取</button>
      </div>
      <template v-else>
        <div class="px-3.5 py-3 border-b border-[#EBEDF0] bg-[#FAFBFF] shrink-0">
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><Users class="w-3 h-3" />直连账号</p>
              <p class="mt-1 text-base font-semibold text-[#1F2329]">{{ validRows.length }}<span class="text-[11px] text-[#8F959E] font-normal"> / {{ rows.length }}</span></p>
              <p v-if="failedCount" class="mt-0.5 text-[10px] text-[#CF1322]">{{ failedCount }} 个读取失败</p>
              <p v-else class="mt-0.5 text-[10px] text-[#237804]">全部读取正常</p>
            </div>
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><Gift class="w-3 h-3" />已有邀请码</p>
              <p class="mt-1 text-base font-semibold text-[#237804]">{{ availableCount }}</p>
              <p class="mt-0.5 text-[10px] text-[#8F959E]">可直接复制分享</p>
            </div>
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1"><CheckCircle2 class="w-3 h-3" />剩余可邀次数</p>
              <p class="mt-1 text-base font-semibold text-[#1F2329]">{{ totalRemaining }}</p>
              <p class="mt-0.5 text-[10px] text-[#8F959E]">所有账号合计</p>
            </div>
            <div class="rounded-lg border border-[#E4E7EE] bg-white p-2.5">
              <p class="text-[10px] text-[#8F959E] inline-flex items-center gap-1">最近刷新</p>
              <p class="mt-1 text-sm font-semibold text-[#1F2329]">{{ updatedLabel() }}</p>
              <p class="mt-0.5 text-[10px] text-[#8F959E]">官方数据可能有缓存</p>
            </div>
          </div>
          <p v-if="error" class="mt-2 text-[11px] text-[#CF1322]">{{ error }}</p>
        </div>

        <div class="flex-1 overflow-y-auto bg-[#F7F8FA] p-3 sm:p-4">
          <div v-if="!rows.length" class="max-w-md mx-auto mt-12 rounded-xl border border-[#E4E7EE] bg-white p-6 text-center text-xs text-[#8F959E]">
            暂无已登录的直连 Muse 账号，接入账号后即可读取官方邀请码。
          </div>
          <div v-else class="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <article v-for="row in rows" :key="row.agent_id" class="rounded-xl border border-[#E4E7EE] bg-white p-3.5 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
              <div class="flex items-start justify-between gap-2">
                <div class="flex items-center gap-2.5 min-w-0">
                  <div class="w-9 h-9 rounded-lg bg-[#3370FF] text-white text-[10px] font-semibold flex items-center justify-center shrink-0">{{ row.display_name.slice(0, 2).toUpperCase() }}</div>
                  <div class="min-w-0">
                    <p class="text-xs font-semibold text-[#1F2329] truncate">{{ row.display_name }}</p>
                    <p class="text-[10px] text-[#8F959E] font-mono truncate">@{{ row.handle }}</p>
                  </div>
                </div>
                <span class="px-1.5 py-0.5 rounded-full text-[10px] font-medium shrink-0" :class="stateLabel(row).cls">{{ stateLabel(row).text }}</span>
              </div>

              <template v-if="row.ok && row.invite">
                <div v-if="row.invite.code" class="mt-3 rounded-lg border border-[#DCE5FA] bg-[#F5F8FF] px-3 py-2.5">
                  <p class="text-[10px] text-[#8F959E]">邀请码</p>
                  <div class="flex items-center justify-between gap-2 mt-0.5">
                    <span class="text-xl font-bold tracking-[0.18em] text-[#1F2329] font-mono">{{ row.invite.code }}</span>
                    <button class="px-2 py-1 rounded-md border border-[#DCE5FA] bg-white text-[#3370FF] hover:bg-[#EBF2FF] text-[10px] inline-flex items-center gap-1" @click="copyText(row.invite?.code, 'code-' + row.agent_id)">
                      <Copy class="w-3 h-3" />{{ copiedKey === 'code-' + row.agent_id ? '已复制' : '复制' }}
                    </button>
                  </div>
                </div>
                <div v-else class="mt-3 rounded-lg border border-dashed border-[#DEE0E3] bg-[#FAFAFB] px-3 py-3 text-center">
                  <p class="text-[11px] text-[#8F959E]">该账号还没有可用的邀请码</p>
                  <button :disabled="busyId !== null" class="mt-2 px-2.5 py-1 rounded-md bg-[#3370FF] text-white text-[10px] disabled:opacity-50" @click="refreshOne(row, true)">
                    {{ busyId === row.agent_id ? '生成中...' : '生成邀请码' }}
                  </button>
                </div>

                <div class="mt-2.5">
                  <div class="flex items-center justify-between text-[10px] text-[#646A73]">
                    <span>已邀请 {{ row.invite.use_count ?? 0 }} / {{ row.invite.max_uses ?? '—' }} 人</span>
                    <span>剩余 {{ row.invite.uses_remaining ?? '—' }} 次</span>
                  </div>
                  <div class="mt-1 h-1.5 rounded-full bg-[#F2F3F5] overflow-hidden">
                    <div class="h-full rounded-full bg-[#3370FF]" :style="{ width: usagePercent(row.invite) + '%' }" />
                  </div>
                </div>

                <p v-if="row.invite.reward?.title" class="mt-2 text-[10px] text-[#237804]">{{ row.invite.reward.title }}<span v-if="row.invite.reward.body" class="text-[#646A73]"> · {{ row.invite.reward.body }}</span></p>

                <div class="mt-3 flex flex-wrap items-center gap-1.5 border-t border-[#F0F1F4] pt-2.5">
                  <button v-if="row.invite.invite_link" class="px-2 py-1 rounded-md border border-[#DEE0E3] text-[#4E5969] hover:border-[#3370FF] hover:text-[#3370FF] text-[10px] inline-flex items-center gap-1" @click="copyText(row.invite?.invite_link, 'link-' + row.agent_id)">
                    <Link2 class="w-3 h-3" />{{ copiedKey === 'link-' + row.agent_id ? '已复制' : '邀请链接' }}
                  </button>
                  <button v-if="row.invite.share_text" class="px-2 py-1 rounded-md border border-[#DEE0E3] text-[#4E5969] hover:border-[#3370FF] hover:text-[#3370FF] text-[10px] inline-flex items-center gap-1" @click="copyText(row.invite?.share_text, 'share-' + row.agent_id)">
                    <Copy class="w-3 h-3" />{{ copiedKey === 'share-' + row.agent_id ? '已复制' : '分享文案' }}
                  </button>
                  <button :disabled="busyId !== null" class="ml-auto px-2 py-1 rounded-md border border-[#DCE5FA] text-[#3370FF] hover:bg-[#F5F8FF] text-[10px] disabled:opacity-50" @click="refreshOne(row)">
                    {{ busyId === row.agent_id ? '读取中...' : '刷新' }}
                  </button>
                </div>
              </template>

              <div v-else class="mt-3 rounded-lg border border-[#FECACA] bg-[#FFF7F6] px-3 py-3">
                <p class="text-[11px] text-[#CF1322]">{{ errorText(row) }}</p>
                <button :disabled="busyId !== null" class="mt-2 px-2.5 py-1 rounded-md border border-[#FECACA] bg-white text-[#CF1322] text-[10px] disabled:opacity-50" @click="refreshOne(row)">重试</button>
              </div>
            </article>
          </div>
        </div>

        <div class="px-4 py-2 border-t border-[#EBEDF0] bg-[#FAFAFB] flex items-center justify-between gap-2 text-[11px] text-[#8F959E] shrink-0 flex-wrap">
          <span>邀请码与分享文案均来自 muse.ai 官方邀请接口</span>
          <span>邀请奖励与兑换规则以 Muse 官方为准</span>
        </div>
      </template>
    </div>
  </div>
</template>
