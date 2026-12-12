<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { X, ChevronDown, ChevronRight, Ban, RefreshCw, Play, Pause, Trash2, Clock, Archive } from 'lucide-vue-next'
import { taskApi } from '@/api/endpoints'
import ChannelFilesPane from '@/components/ChannelFilesPane.vue'
import ChannelMemoryPane from '@/components/ChannelMemoryPane.vue'
import ScheduledJobsSection from '@/components/ScheduledJobsSection.vue'
import type { AgentOut, ChannelOut, ContextBundleOut, MessageOut, MuseNativeTaskOut, TaskOut } from '@/types/muse'

const nowMs = ref(Date.now())
let clockTimer: number | null = null
onMounted(() => { clockTimer = window.setInterval(() => { nowMs.value = Date.now() }, 30000) })
onUnmounted(() => { if (clockTimer !== null) window.clearInterval(clockTimer) })

const props = defineProps<{
  open: boolean; activeTab: 'tasks' | 'ctx' | 'files'; channelId: number | null; tasks: TaskOut[]; museNativeTasks: MuseNativeTaskOut[];
  museNativeLoading: boolean; agents: AgentOut[]; channels: ChannelOut[]; messages: MessageOut[]; contextBundle: ContextBundleOut | null
}>()

const emit = defineEmits<{
  (e: 'close'): void; (e: 'changeTab', tab: 'tasks' | 'ctx' | 'files'): void
  (e: 'pinContext', payload: { content: string; kind: 'decision' | 'fact' }): void
  (e: 'deleteContext', itemId: number): void
  (e: 'refreshContext'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
  (e: 'cancelTask', taskId: number): void; (e: 'reassignTask', payload: { taskId: number; agentId: number }): void
  (e: 'refreshMuseTasks'): void
  (e: 'controlMuseTask', payload: { agentId: number; jobId: string; action: 'pause' | 'resume' | 'run' | 'delete' }): void
  (e: 'clearExpiredMuseTasks', items: Array<{ agentId: number; jobId: string }>): void
  (e: 'previewImage', url: string): void; (e: 'jumpMessage', msgId: number): void
}>()

const expandedTaskId = ref<number | null>(null)
const taskDetails = ref<Record<number, TaskOut>>({})
const showArchivedNative = ref(false)
const showArchivedHub = ref(false)

function nativeTaskStatus(mt: MuseNativeTaskOut): { label: string; cls: string; expired: boolean } {
  if (!mt.enabled) return { label: '已暂停', cls: 'bg-[#F2F3F5] text-[#8F959E]', expired: false }
  const isOnce = mt.schedule_key.startsWith('runonce')
  const targetMs = mt.next_run_at_utc ? mt.next_run_at_utc * 1000 : null
  if (isOnce && (!targetMs || targetMs <= nowMs.value)) return { label: '已到期', cls: 'bg-[#F2F3F5] text-[#646A73]', expired: true }
  if (targetMs && targetMs <= nowMs.value) return { label: '已过期', cls: 'bg-[#FFF0DB] text-[#D46B08]', expired: true }
  return { label: isOnce ? '待触发' : '定时中', cls: 'bg-[#EBF2FF] text-[#3370FF]', expired: false }
}

const activeNativeTasks = computed(() => props.museNativeTasks.filter((m) => m.enabled && !nativeTaskStatus(m).expired))
const archivedNativeTasks = computed(() => props.museNativeTasks.filter((m) => !m.enabled || nativeTaskStatus(m).expired))
const expiredNativeTasks = computed(() => props.museNativeTasks.filter((m) => nativeTaskStatus(m).expired))

const activeHubTasks = computed(() => props.tasks.filter((t) => ['pending', 'running', 'waiting_human'].includes(t.status)))
const archivedHubTasks = computed(() => props.tasks.filter((t) => !['pending', 'running', 'waiting_human'].includes(t.status)))
const activeTotalCount = computed(() => activeNativeTasks.value.length + activeHubTasks.value.length)
const mediaCount = computed(() => props.messages.reduce((n, m) => n + (m.meta?.attachments?.length || 0), 0))
const memoryCount = computed(() => (props.contextBundle?.tier1 || []).filter((i) => i.kind !== 'thread_summary').length)

function formatNextRun(mt: MuseNativeTaskOut): string {
  if (!mt.next_run_at_utc) return mt.schedule_key.startsWith('runonce') ? '已触发/无后续排期' : (mt.schedule_key || '未排期')
  const targetMs = mt.next_run_at_utc * 1000
  const diffMin = Math.round((targetMs - nowMs.value) / 60000)
  const d = new Date(targetMs)
  const hhmm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  const md = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  if (diffMin <= 0) return `已过 ${Math.abs(diffMin)} 分钟 (${md} ${hhmm})`
  if (diffMin < 60) return `${diffMin} 分钟后 (${hhmm})`
  if (diffMin < 1440) return `${Math.floor(diffMin / 60)} 小时后 (${hhmm})`
  return `${md} ${hhmm}`
}

function hubStatusText(t: TaskOut): string {
  if (t.status === 'running') return `进行中 ${t.progress}%`
  const map: Record<TaskOut['status'], string> = {
    pending: '排队中', running: '进行中', waiting_human: '待审批', done: '已完成', failed: '已失败', cancelled: '已取消',
  }
  return map[t.status] || t.status
}

function toggleTask(taskId: number) {
  if (expandedTaskId.value === taskId) { expandedTaskId.value = null; return }
  expandedTaskId.value = taskId
  taskApi.detail(taskId).then((d) => { taskDetails.value[taskId] = d }).catch(() => {})
}

function agentHandle(id: number | null): string {
  return id ? `@${props.agents.find((a) => a.id === id)?.handle || id}` : '待领取'
}

function badgeClass(status: TaskOut['status']): string {
  if (status === 'done') return 'bg-[#E8F8E5] text-[#2EA121]'
  if (status === 'running') return 'bg-[#EBF2FF] text-[#3370FF]'
  if (status === 'waiting_human') return 'bg-[#FFF0DB] text-[#D46B08]'
  if (status === 'failed' || status === 'cancelled') return 'bg-[#FEECEB] text-[#F54A45]'
  return 'bg-[#F2F3F5] text-[#646A73]'
}
</script>

<template>
  <aside v-if="open" class="fixed inset-y-0 right-0 z-40 w-[88vw] max-w-[340px] shadow-2xl lg:static lg:z-auto lg:w-[310px] lg:shadow-none shrink-0 border-l border-[#DEE0E3] bg-white flex flex-col">
    <div class="h-[56px] px-4 border-b border-[#EBEDF0] flex items-center justify-between shrink-0 whitespace-nowrap">
      <div class="flex items-center gap-4 text-[13px] text-[#646A73] h-full">
        <button class="h-full shrink-0" :class="activeTab === 'tasks' ? 'tab-active' : 'hover:text-[#1F2329]'" @click="emit('changeTab', 'tasks')">
          任务 ({{ activeTotalCount }})
        </button>
        <button class="h-full shrink-0" :class="activeTab === 'files' ? 'tab-active' : 'hover:text-[#1F2329]'" @click="emit('changeTab', 'files')">
          文件 ({{ mediaCount }})
        </button>
        <button class="h-full shrink-0" :class="activeTab === 'ctx' ? 'tab-active' : 'hover:text-[#1F2329]'" @click="emit('changeTab', 'ctx')">
          记忆 ({{ memoryCount }})
        </button>
      </div>
      <button class="text-[#8F959E] hover:text-[#1F2329] p-1 shrink-0" @click="emit('close')"><X class="w-4 h-4" /></button>
    </div>

    <!-- 任务看板：站内秒级定时 + Meta 原生定时 + 活跃任务单 -->
    <div v-if="activeTab === 'tasks'" class="flex-1 overflow-y-auto feishu-scroll p-3 space-y-3 text-xs">
      <ScheduledJobsSection :channel-id="channelId" :agents="agents" :channels="channels" @toast="emit('toast', $event)" />
      <div class="space-y-2">
        <div class="flex items-center justify-between text-[11px] text-[#646A73] px-0.5">
          <span class="font-semibold text-[#1F2329]">Meta 原生定时 ({{ activeNativeTasks.length }})</span>
          <button class="inline-flex items-center gap-1 text-[#3370FF] hover:underline" :disabled="museNativeLoading" @click="emit('refreshMuseTasks')">
            <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': museNativeLoading }" />同步
          </button>
        </div>

        <div v-for="mt in activeNativeTasks" :key="`${mt.agent_id}-${mt.job_id}`" class="p-2.5 rounded-lg border border-[#DCE5FA] bg-[#F8FAFF] space-y-1.5">
          <div class="flex items-start justify-between gap-2">
            <span class="font-medium text-[#1F2329] leading-snug break-words">{{ mt.title }}</span>
            <span class="px-1.5 py-0.5 rounded text-[10px] font-medium shrink-0" :class="nativeTaskStatus(mt).cls">{{ nativeTaskStatus(mt).label }}</span>
          </div>
          <div class="flex items-center justify-between text-[11px] text-[#646A73] gap-2">
            <span class="px-1.5 py-0.5 rounded bg-[#EBF2FF] text-[#3370FF] font-medium">@{{ mt.agent_handle }}</span>
            <span class="inline-flex items-center gap-1 text-[#8F959E] truncate"><Clock class="w-3 h-3 shrink-0" />{{ formatNextRun(mt) }}</span>
          </div>
          <div class="flex items-center gap-1.5 pt-0.5 text-[11px]">
            <button class="px-2 py-0.5 rounded border border-[#DEE0E3] bg-white hover:border-[#3370FF] hover:text-[#3370FF] inline-flex items-center gap-1" @click="emit('controlMuseTask', { agentId: mt.agent_id, jobId: mt.job_id, action: 'pause' })">
              <Pause class="w-3 h-3" />暂停
            </button>
            <button class="px-2 py-0.5 rounded border border-[#DEE0E3] bg-white hover:border-[#3370FF] hover:text-[#3370FF]" @click="emit('controlMuseTask', { agentId: mt.agent_id, jobId: mt.job_id, action: 'run' })">立即执行</button>
            <button title="删除" class="ml-auto p-1 rounded text-[#8F959E] hover:text-[#F54A45] hover:bg-[#FEECEB]" @click="emit('controlMuseTask', { agentId: mt.agent_id, jobId: mt.job_id, action: 'delete' })"><Trash2 class="w-3 h-3" /></button>
          </div>
        </div>

        <!-- 折叠归档的已过期 / 已暂停原生任务 -->
        <div v-if="archivedNativeTasks.length > 0" class="rounded-lg border border-[#EBEDF0] bg-[#FAFAFB] overflow-hidden">
          <div class="px-2.5 py-1.5 flex items-center justify-between gap-2 text-[11px] text-[#646A73]">
            <button class="flex items-center gap-1 hover:text-[#1F2329]" @click="showArchivedNative = !showArchivedNative">
              <ChevronDown v-if="showArchivedNative" class="w-3 h-3" /><ChevronRight v-else class="w-3 h-3" />
              <Archive class="w-3 h-3" /><span>已到期 / 已暂停 ({{ archivedNativeTasks.length }})</span>
            </button>
            <button
              v-if="expiredNativeTasks.length > 0"
              class="text-[10px] text-[#F54A45] hover:underline shrink-0"
              @click="emit('clearExpiredMuseTasks', expiredNativeTasks.map((m) => ({ agentId: m.agent_id, jobId: m.job_id })))"
            >
              清理已过期
            </button>
          </div>
          <div v-if="showArchivedNative" class="px-2.5 pb-2 space-y-1.5 border-t border-[#EBEDF0] pt-2">
            <div v-for="mt in archivedNativeTasks" :key="`a-${mt.agent_id}-${mt.job_id}`" class="p-2 rounded bg-white border border-[#EBEDF0] space-y-1 opacity-85">
              <div class="flex items-start justify-between gap-1.5">
                <span class="text-[#4E5969] leading-snug break-words">{{ mt.title }}</span>
                <span class="px-1 py-0.5 rounded text-[10px] shrink-0" :class="nativeTaskStatus(mt).cls">{{ nativeTaskStatus(mt).label }}</span>
              </div>
              <div class="flex items-center justify-between text-[10px] text-[#8F959E]">
                <span>@{{ mt.agent_handle }} · {{ formatNextRun(mt) }}</span>
                <div class="flex items-center gap-1">
                  <button v-if="!mt.enabled" class="text-[#3370FF] hover:underline inline-flex items-center gap-0.5" @click="emit('controlMuseTask', { agentId: mt.agent_id, jobId: mt.job_id, action: 'resume' })"><Play class="w-2.5 h-2.5" />恢复</button>
                  <button title="删除" class="p-0.5 hover:text-[#F54A45]" @click="emit('controlMuseTask', { agentId: mt.agent_id, jobId: mt.job_id, action: 'delete' })"><Trash2 class="w-3 h-3" /></button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 站内派发活跃任务单 -->
      <div v-if="activeHubTasks.length > 0" class="text-[11px] font-semibold text-[#1F2329] px-0.5 pt-1">进行中任务单 ({{ activeHubTasks.length }})</div>
      <div v-if="activeTotalCount === 0 && archivedNativeTasks.length === 0 && archivedHubTasks.length === 0" class="py-8 text-center text-[#8F959E]">
        当前频道暂无任务（口头安排给 Muse 或点「派任务」均会自动同步）
      </div>

      <div v-for="t in activeHubTasks" :key="t.id" class="p-3 rounded-lg border border-[#DEE0E3] hover:border-[#3370FF]/70 bg-white transition space-y-2">
        <div class="flex items-center justify-between gap-2 cursor-pointer" @click="toggleTask(t.id)">
          <span class="font-medium text-[#1F2329] text-[13px] truncate flex items-center gap-1">
            <ChevronDown v-if="expandedTaskId === t.id" class="w-3.5 h-3.5 text-[#8F959E] shrink-0" /><ChevronRight v-else class="w-3.5 h-3.5 text-[#8F959E] shrink-0" />
            #{{ t.id }} {{ t.title }}
          </span>
          <span class="px-1.5 py-0.5 rounded font-medium shrink-0 whitespace-nowrap" :class="badgeClass(t.status)">{{ hubStatusText(t) }}</span>
        </div>
        <div class="w-full h-1.5 rounded-full bg-[#F2F3F5] overflow-hidden"><div class="h-full rounded-full bg-[#3370FF] transition-all" :style="{ width: `${Math.max(4, t.progress)}%` }" /></div>
        <div class="flex items-center justify-between text-[#8F959E] whitespace-nowrap"><span>负责：{{ agentHandle(t.assignee_agent_id) }}</span><span>{{ t.priority }}</span></div>
        <div v-if="t.current_step" class="text-[#646A73] truncate">{{ t.current_step }}</div>
        <div v-if="expandedTaskId === t.id" class="pt-2 border-t border-[#F0F1F2] space-y-2">
          <div v-for="run in taskDetails[t.id]?.agent_runs || []" :key="run.id" class="space-y-1 text-[11px] text-[#646A73]">
            <div class="font-medium text-[#1F2329]">Run #{{ run.id }}（{{ run.status }}）</div>
            <div v-for="step in run.steps" :key="step.id" class="flex justify-between gap-2 pl-2">
              <span class="truncate">{{ step.step_no }}. {{ step.kind }}</span>
              <span class="text-[#8F959E] truncate max-w-[140px]">{{ step.detail.current_step || step.detail.status || 'ok' }}</span>
            </div>
          </div>
          <div class="flex items-center gap-1.5 pt-1">
            <select class="flex-1 text-[11px] border border-[#DEE0E3] rounded px-1.5 py-1 bg-white" @change="emit('reassignTask', { taskId: t.id, agentId: Number(($event.target as HTMLSelectElement).value) })">
              <option value="" disabled selected>转派给...</option>
              <option v-for="a in agents" :key="a.id" :value="a.id">@{{ a.handle }}</option>
            </select>
            <button title="取消任务" class="px-2 py-1 rounded border border-[#DEE0E3] text-[#646A73] hover:text-[#F54A45] hover:border-[#F54A45] flex items-center gap-1 shrink-0" @click="emit('cancelTask', t.id)"><Ban class="w-3 h-3" />取消</button>
          </div>
        </div>
      </div>

      <!-- 折叠归档的已完成 / 已结束任务单（永不堆叠刷屏） -->
      <div v-if="archivedHubTasks.length > 0" class="rounded-lg border border-[#EBEDF0] bg-[#FAFAFB] overflow-hidden">
        <button class="w-full px-2.5 py-2 flex items-center justify-between text-[11px] text-[#646A73] hover:text-[#1F2329]" @click="showArchivedHub = !showArchivedHub">
          <span class="flex items-center gap-1">
            <ChevronDown v-if="showArchivedHub" class="w-3 h-3" /><ChevronRight v-else class="w-3 h-3" />
            <Archive class="w-3 h-3" />已完成 / 已结束任务 ({{ archivedHubTasks.length }})
          </span>
          <span class="text-[10px] text-[#8F959E]">{{ showArchivedHub ? '收起' : '展开查看' }}</span>
        </button>
        <div v-if="showArchivedHub" class="px-2.5 pb-2.5 space-y-1.5 border-t border-[#EBEDF0] pt-2">
          <div v-for="t in archivedHubTasks" :key="`h-${t.id}`" class="p-2 rounded bg-white border border-[#EBEDF0] space-y-1 opacity-85">
            <div class="flex items-center justify-between gap-2">
              <span class="font-medium text-[#4E5969] truncate">#{{ t.id }} {{ t.title }}</span>
              <span class="px-1.5 py-0.5 rounded text-[10px] shrink-0" :class="badgeClass(t.status)">{{ hubStatusText(t) }}</span>
            </div>
            <div class="text-[10px] text-[#8F959E] flex justify-between"><span>{{ agentHandle(t.assignee_agent_id) }}</span><span>{{ t.current_step || '' }}</span></div>
          </div>
        </div>
      </div>
    </div>

    <ChannelFilesPane v-else-if="activeTab === 'files'" :messages="messages" @preview-image="emit('previewImage', $event)" @jump-message="emit('jumpMessage', $event)" />
    <ChannelMemoryPane v-else :channel-id="channelId" :context-bundle="contextBundle" :agents="agents" @pin-context="emit('pinContext', $event)" @delete-context="emit('deleteContext', $event)" @refresh-context="emit('refreshContext')" @toast="emit('toast', $event)" />
  </aside>
</template>
