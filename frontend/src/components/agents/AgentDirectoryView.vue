<script setup lang="ts">
import { ref } from 'vue'
import { Plus, MessageCircle, Globe, Settings2, Sparkles, Monitor, Brain, Settings, HeartPulse, Users, Gauge, Gift } from 'lucide-vue-next'
import { agentApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import FleetProfileModal from '@/components/agents/FleetProfileModal.vue'
import AgentQuotaInline from '@/components/agents/AgentQuotaInline.vue'
import AgentQuotaCenter from '@/components/agents/AgentQuotaCenter.vue'
import AgentInviteCenter from '@/components/agents/AgentInviteCenter.vue'
import type { AgentHealthResultOut, AgentOut } from '@/types/muse'

defineProps<{ agents: AgentOut[]; onlineCount: number }>()
const emit = defineEmits<{
  (e: 'addAgent'): void
  (e: 'openDm', agentId: number): void
  (e: 'editAgent', agent: AgentOut): void
  (e: 'cloudLogin', agent: AgentOut): void
  (e: 'openVmScreen', agent: AgentOut): void
  (e: 'openWorkspaceFiles', agent: AgentOut): void
  (e: 'openSettings'): void
  (e: 'goRoles'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
  (e: 'refreshed'): void
}>()

const checkingHealth = ref(false)
const fleetProfileOpen = ref(false)
const quotaCenterOpen = ref(false)
const quotaCenterAgentId = ref<number | null>(null)
const inviteCenterOpen = ref(false)
const healthMap = ref<Record<number, AgentHealthResultOut>>({})

function openQuotaCenter(agentId?: number) {
  quotaCenterAgentId.value = agentId ?? null
  quotaCenterOpen.value = true
}

async function runHealthCheck() {
  if (checkingHealth.value) return
  checkingHealth.value = true
  try {
    const res = await agentApi.healthCheck(true)
    const next: Record<number, AgentHealthResultOut> = {}
    for (const row of res.results || []) next[row.agent_id] = row
    healthMap.value = next
    const okCount = (res.results || []).filter((r) => r.ok || r.refreshed).length
    emit('toast', { text: `巡检完成：${okCount}/${res.checked} 个 Muse 正常`, tone: okCount === res.checked ? 'success' : 'info' })
    emit('refreshed')
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '巡检失败', tone: 'error' })
  } finally {
    checkingHealth.value = false
  }
}

function statusBadge(s: AgentOut['status']) {
  if (s === 'auth_expired') return { text: 'Cookie 失效', cls: 'bg-[#FEECEB] text-[#F54A45]' }
  if (s === 'working' || s === 'thinking') return { text: '思考执行中', cls: 'bg-[#EBF2FF] text-[#3370FF]' }
  if (s === 'waiting_human') return { text: '等待审批', cls: 'bg-[#FFF0DB] text-[#D46B08]' }
  if (s === 'pending_handshake') return { text: '待交手', cls: 'bg-[#F2F3F5] text-[#646A73]' }
  return { text: '空闲在线', cls: 'bg-[#E8F8E5] text-[#237804]' }
}

function avatarColor(seed: number): string {
  const palette = ['bg-[#3370FF]', 'bg-[#00B96B]', 'bg-[#FF8800]', 'bg-[#7B61FF]', 'bg-[#00A3BF]']
  return palette[seed % palette.length]
}
</script>

<template>
  <main class="flex-1 min-w-0 flex flex-col bg-[#F7F8FA] overflow-hidden">
    <header class="min-h-[56px] py-2.5 px-3.5 sm:px-6 bg-white border-b border-[#DEE0E3] flex items-center justify-between gap-2.5 flex-wrap shrink-0">
      <div class="min-w-0">
        <h1 class="text-[15px] sm:text-base font-semibold text-[#1F2329]">我的 Muse 军团</h1>
        <p class="text-[11px] sm:text-xs text-[#8F959E] truncate">已接入 {{ agents.length }} 个 · 在线 {{ onlineCount }} 个</p>
      </div>
      <div class="flex items-center gap-1.5 sm:gap-2 shrink-0">
        <button :disabled="checkingHealth" title="批量探测所有直连 Muse 虚拟机连通性并在失效时自动续期" class="px-2.5 py-1.5 rounded-lg border border-[#B7EB8F] bg-[#F6FFED] text-[#237804] hover:bg-[#E8F8E5] disabled:opacity-50 text-xs font-medium inline-flex items-center gap-1" @click="runHealthCheck">
          <HeartPulse class="w-3.5 h-3.5" :class="{ 'animate-pulse': checkingHealth }" />{{ checkingHealth ? '巡检中...' : '一键巡检' }}
        </button>
        <button title="查看全部 Muse 账号的官方额度与用量" class="px-2.5 py-1.5 rounded-lg border border-[#DCE5FA] bg-[#F5F8FF] text-[#3370FF] hover:bg-[#EBF2FF] text-xs font-medium inline-flex items-center gap-1" @click="openQuotaCenter()">
          <Gauge class="w-3.5 h-3.5" />额度总览
        </button>
        <button title="查看全部 Muse 账号的原生邀请码" class="px-2.5 py-1.5 rounded-lg border border-[#C7E7D1] bg-[#F4FBF5] text-[#237804] hover:bg-[#E8F8E5] text-xs font-medium inline-flex items-center gap-1" @click="inviteCenterOpen = true">
          <Gift class="w-3.5 h-3.5" />邀请码
        </button>
        <button title="统一设置全军团主人称呼 (USER.md) 与公共守则 (AGENTS.md)" class="px-2.5 py-1.5 rounded-lg border border-[#FFD591] bg-[#FFF7E6] text-[#AD4E00] hover:bg-[#FFE7BA] text-xs font-medium inline-flex items-center gap-1" @click="fleetProfileOpen = true">
          <Users class="w-3.5 h-3.5" />全军团档案
        </button>
        <button title="系统设置与手机告警 Webhook" class="p-1.5 rounded-lg border border-[#DEE0E3] bg-white text-[#4E5969] hover:text-[#3370FF] hover:border-[#3370FF]" @click="emit('openSettings')">
          <Settings class="w-4 h-4" />
        </button>
        <button class="px-3 py-1.5 rounded-lg border border-[#DCE5FA] bg-[#F5F8FF] text-[#3370FF] hover:bg-[#EBF2FF] text-xs font-medium inline-flex items-center gap-1.5" @click="emit('goRoles')">
          <Sparkles class="w-3.5 h-3.5" />逛角色模板库
        </button>
        <button class="px-3.5 py-1.5 rounded-lg bg-[#3370FF] hover:bg-[#2860E1] text-white text-xs font-medium inline-flex items-center gap-1.5 shadow-sm" @click="emit('addAgent')">
          <Plus class="w-4 h-4" />接入新 Muse
        </button>
      </div>
    </header>

    <div class="flex-1 overflow-y-auto feishu-scroll p-3.5 sm:p-6">
      <div v-if="agents.length === 0" class="max-w-md mx-auto mt-16 p-8 rounded-2xl bg-white border border-[#E6E9F0] text-center space-y-3">
        <p class="text-sm font-semibold text-[#1F2329]">还没有接入任何 Muse 成员</p>
        <p class="text-xs text-[#8F959E]">点击右上角「接入新 Muse」，支持云端隔离浏览器一键登录你的 5～6 个 Meta Muse 账号</p>
        <button class="px-4 py-2 rounded-lg bg-[#3370FF] text-white text-xs font-medium" @click="emit('addAgent')">立即接入第一个 Muse</button>
      </div>

      <div v-else class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 max-w-6xl">
        <div v-for="a in agents" :key="a.id" class="rounded-xl bg-white border border-[#E4E7EE] hover:border-[#3370FF]/60 shadow-[0_2px_10px_rgba(0,0,0,0.03)] p-4 flex flex-col justify-between gap-3 transition">
          <div class="space-y-3">
            <div class="flex items-start justify-between gap-3">
              <div class="flex items-center gap-3 min-w-0">
                <div class="w-11 h-11 rounded-xl text-white text-sm font-semibold flex items-center justify-center shrink-0" :class="avatarColor(a.id + 2)">
                  {{ a.display_name.slice(0, 2).toUpperCase() }}
                </div>
                <div class="min-w-0">
                  <div class="flex items-center gap-1.5">
                    <span class="text-[15px] font-semibold text-[#1F2329] truncate">{{ a.display_name }}</span>
                    <span class="px-1.5 py-0.5 rounded bg-[#EEF2FF] text-[#4338CA] text-[10px] font-medium shrink-0">{{ a.role || 'member' }}</span>
                  </div>
                  <div class="text-xs text-[#8F959E] font-mono truncate">@{{ a.handle }} · {{ a.transport === 'muse_direct' ? (a.approval_policy === 'yolo' ? 'Meta直连·YOLO' : 'Meta直连·手动批') : a.transport }}</div>
                </div>
              </div>
              <span class="px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0" :class="statusBadge(a.status).cls">
                {{ statusBadge(a.status).text }}
              </span>
            </div>

            <div class="p-2.5 rounded-lg bg-[#F7F8FA] border border-[#EEF0F4] text-xs text-[#4E5969] line-clamp-2 min-h-[44px]">
              {{ a.system_prompt?.trim() || '未单独设置人设（已自动启用默认团队协作守则，可去角色库一键赋予人设）' }}
            </div>
            <AgentQuotaInline v-if="a.transport === 'muse_direct' && a.has_muse_cookie" :agent-id="a.id" @open-detail="openQuotaCenter" />
            <div v-if="healthMap[a.id]" class="text-[11px] px-2.5 py-1 rounded-md border flex items-center justify-between" :class="healthMap[a.id].ok ? 'bg-[#E8F8E5] border-[#B7EB8F] text-[#237804]' : healthMap[a.id].refreshed ? 'bg-[#EBF2FF] border-[#BFD5FF] text-[#3370FF]' : 'bg-[#FEECEB] border-[#FECACA] text-[#CF1322]'">
              <span>{{ healthMap[a.id].ok ? 'VM 健康在线' : healthMap[a.id].refreshed ? 'Cookie 已自动无头续期' : (healthMap[a.id].error || healthMap[a.id].status) }}</span>
              <span v-if="healthMap[a.id].latency_ms" class="font-mono">{{ healthMap[a.id].latency_ms }}ms</span>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-1.5 pt-1 border-t border-[#F0F1F4] text-xs">
            <button class="flex-1 py-1.5 rounded-md bg-[#EBF2FF] hover:bg-[#D8E6FF] text-[#245BDB] font-medium inline-flex items-center justify-center gap-1" @click="emit('openDm', a.id)">
              <MessageCircle class="w-3.5 h-3.5" />1v1 单聊
            </button>
            <button v-if="a.transport === 'muse_direct'" title="查看并接管此 Muse 虚拟机实时屏幕" class="px-2.5 py-1.5 rounded-md border border-[#BFD5FF] bg-[#F5F8FF] hover:bg-[#EBF2FF] text-[#245BDB] font-medium inline-flex items-center gap-1" @click="emit('openVmScreen', a)">
              <Monitor class="w-3.5 h-3.5" />看VM
            </button>
            <button v-if="a.transport === 'muse_direct'" title="在线读写 VM 原生 SOUL.md / MEMORY.md 与文件" class="px-2.5 py-1.5 rounded-md border border-[#DEE0E3] hover:border-[#3370FF] hover:text-[#3370FF] text-[#4E5969] inline-flex items-center gap-1" @click="emit('openWorkspaceFiles', a)">
              <Brain class="w-3.5 h-3.5" />灵魂/文件
            </button>
            <button v-if="a.transport === 'muse_direct'" class="px-2.5 py-1.5 rounded-md border border-[#DEE0E3] hover:border-[#3370FF] hover:text-[#3370FF] text-[#4E5969] inline-flex items-center gap-1" @click="emit('cloudLogin', a)">
              <Globe class="w-3.5 h-3.5" />云端登录
            </button>
            <button class="px-2.5 py-1.5 rounded-md border border-[#DEE0E3] hover:border-[#3370FF] hover:text-[#3370FF] text-[#4E5969] inline-flex items-center gap-1" @click="emit('editAgent', a)">
              <Settings2 class="w-3.5 h-3.5" />备注/配置
            </button>
          </div>
        </div>
      </div>
    </div>

    <FleetProfileModal :open="fleetProfileOpen" :agents="agents" @close="fleetProfileOpen = false" @toast="emit('toast', $event)" />
    <AgentQuotaCenter :open="quotaCenterOpen" :initial-agent-id="quotaCenterAgentId" @close="quotaCenterOpen = false" />
    <AgentInviteCenter :open="inviteCenterOpen" @close="inviteCenterOpen = false" />
  </main>
</template>
