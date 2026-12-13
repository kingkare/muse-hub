<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { AlarmClock, Plus, Play, Pause, Trash2, Zap } from 'lucide-vue-next'
import { scheduledJobApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, ChannelOut, ScheduledJobOut } from '@/types/muse'

const props = defineProps<{ channelId: number | null; agents: AgentOut[]; channels: ChannelOut[] }>()
const emit = defineEmits<{ (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void }>()

const jobs = ref<ScheduledJobOut[]>([])
const loading = ref(false)
const formOpen = ref(false)
const title = ref('')
const prompt = ref('')
const targetAgentId = ref<number | ''>('')
const scheduleType = ref<'once' | 'interval' | 'daily'>('once')
const delaySeconds = ref(60)
const intervalSeconds = ref(300)
const dailyTime = ref('09:00')
const destinationType = ref<'main' | 'dm' | 'group'>('main')
const destinationChannelId = ref<number | ''>('')
const groupChannels = computed(() => {
  const agentId = Number(targetAgentId.value) || 0
  return props.channels.filter((c) => c.channel_type === 'group' && (!agentId || c.members.some((m) => m.agent_id === agentId)))
})

async function loadJobs() {
  if (!props.channelId) { jobs.value = []; return }
  loading.value = true
  try {
    const res = await scheduledJobApi.list(props.channelId)
    jobs.value = res.items || []
  } catch {
    jobs.value = []
  } finally {
    loading.value = false
  }
}

async function createJob() {
  if (!props.channelId || !title.value.trim() || !prompt.value.trim()) return
  if (destinationType.value === 'dm' && !targetAgentId.value) {
    emit('toast', { text: '私聊目的地需要先选择目标 Agent', tone: 'error' }); return
  }
  if (destinationType.value === 'group' && !destinationChannelId.value) {
    emit('toast', { text: '请选择要发送的群聊', tone: 'error' }); return
  }
  const body: Record<string, unknown> = {
    channel_id: props.channelId,
    target_agent_id: targetAgentId.value || null,
    destination_type: destinationType.value,
    title: title.value.trim(),
    prompt: prompt.value.trim(),
    schedule_type: scheduleType.value,
    timezone: 'Asia/Shanghai',
  }
  if (destinationType.value === 'group') body.destination_channel_id = Number(destinationChannelId.value)
  if (scheduleType.value === 'once') body.delay_seconds = Math.max(0, Number(delaySeconds.value) || 0)
  else if (scheduleType.value === 'interval') body.interval_seconds = Math.max(10, Number(intervalSeconds.value) || 60)
  else body.daily_time = dailyTime.value.trim()
  try {
    await scheduledJobApi.create(body)
    title.value = ''; prompt.value = ''; formOpen.value = false
    destinationType.value = 'main'; destinationChannelId.value = ''
    emit('toast', { text: '已创建站内秒级定时任务', tone: 'success' })
    await loadJobs()
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '创建定时任务失败', tone: 'error' })
  }
}

async function toggleEnabled(job: ScheduledJobOut) {
  try {
    await scheduledJobApi.update(job.id, { enabled: !job.enabled })
    await loadJobs()
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '切换失败', tone: 'error' })
  }
}

async function runNow(job: ScheduledJobOut) {
  try {
    await scheduledJobApi.runNow(job.id)
    emit('toast', { text: `已立即触发「${job.title}」`, tone: 'success' })
    await loadJobs()
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '执行失败', tone: 'error' })
  }
}

async function removeJob(job: ScheduledJobOut) {
  try {
    await scheduledJobApi.remove(job.id)
    await loadJobs()
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '删除失败', tone: 'error' })
  }
}

function channelName(id: number | null | undefined): string {
  return props.channels.find((c) => c.id === id)?.name || '当前频道'
}

function destinationLabel(job: ScheduledJobOut): string {
  if (job.destination_type === 'dm') return '私聊 · 目标 Agent'
  if (job.destination_type === 'group') return `群聊 · ${channelName(job.destination_channel_id)}`
  return `主会话 · ${channelName(job.channel_id)}`
}

function scheduleLabel(job: ScheduledJobOut): string {
  if (job.schedule_type === 'daily') return `每天 ${job.daily_time}`
  if (job.schedule_type === 'interval') return `每 ${job.interval_seconds}s`
  return job.next_run_at ? `单次 · ${new Date(job.next_run_at).toLocaleTimeString('zh-CN', { hour12: false })}` : '单次 · 已完成'
}

watch(() => props.channelId, loadJobs, { immediate: true })
</script>

<template>
  <div class="space-y-2 pb-2 border-b border-[#EBEDF0]">
    <div class="flex items-center justify-between text-[11px] px-0.5">
      <span class="font-semibold text-[#1F2329] inline-flex items-center gap-1">
        <AlarmClock class="w-3.5 h-3.5 text-[#00B96B]" />站内精准定时 ({{ jobs.filter((j) => j.enabled).length }})
      </span>
      <button class="text-[#3370FF] hover:underline inline-flex items-center gap-0.5 font-medium" @click="formOpen = !formOpen">
        <Plus class="w-3 h-3" />{{ formOpen ? '收起' : '新建定时' }}
      </button>
    </div>

    <form v-if="formOpen" class="p-2.5 rounded-lg border border-[#B7EB8F] bg-[#F6FFED] space-y-2 text-[11px]" @submit.prevent="createJob">
      <input v-model="title" required placeholder="标题（如：10秒提醒喝水）" class="w-full px-2 py-1.5 rounded border border-[#DEE0E3] bg-white" />
      <textarea v-model="prompt" required rows="2" placeholder="到点发送的提醒内容，或派给 Muse 执行的指令" class="w-full px-2 py-1.5 rounded border border-[#DEE0E3] bg-white resize-none" />
      <div class="grid grid-cols-2 gap-1.5">
        <select v-model="targetAgentId" class="px-2 py-1 rounded border border-[#DEE0E3] bg-white">
          <option value="">纯群提醒（不调 AI）</option>
          <option v-for="a in agents" :key="a.id" :value="a.id">派给 @{{ a.handle }}</option>
        </select>
        <select v-model="scheduleType" class="px-2 py-1 rounded border border-[#DEE0E3] bg-white">
          <option value="once">倒计时一次</option>
          <option value="interval">每隔 N 秒</option>
          <option value="daily">每天固定点</option>
        </select>
      </div>
      <div class="grid grid-cols-2 gap-1.5">
        <select v-model="destinationType" class="px-2 py-1 rounded border border-[#DEE0E3] bg-white">
          <option value="main">主会话（当前频道）</option>
          <option value="dm">私聊（目标 Agent 1v1）</option>
          <option value="group">所选群聊</option>
        </select>
        <select v-if="destinationType === 'group'" v-model="destinationChannelId" class="px-2 py-1 rounded border border-[#DEE0E3] bg-white">
          <option value="">选择群聊</option>
          <option v-for="c in groupChannels" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select>
        <span v-else class="px-2 py-1 text-[#8F959E]">{{ destinationType === 'dm' ? '发到目标 Agent 的私聊' : '发到当前打开的主会话' }}</span>
      </div>
      <div v-if="scheduleType === 'once'" class="flex items-center gap-1.5">
        <input v-model.number="delaySeconds" type="number" min="0" class="w-20 px-2 py-1 rounded border border-[#DEE0E3] bg-white" />
        <span class="text-[#646A73]">秒后</span>
        <button v-for="s in [10, 60, 300]" :key="s" type="button" class="px-1.5 py-0.5 rounded bg-white border border-[#DEE0E3] hover:border-[#3370FF]" @click="delaySeconds = s">{{ s < 60 ? `${s}s` : `${s / 60}m` }}</button>
      </div>
      <div v-else-if="scheduleType === 'interval'" class="flex items-center gap-1.5">
        <span class="text-[#646A73]">每</span>
        <input v-model.number="intervalSeconds" type="number" min="10" class="w-20 px-2 py-1 rounded border border-[#DEE0E3] bg-white" />
        <span class="text-[#646A73]">秒重复（≥10s）</span>
      </div>
      <div v-else class="flex items-center gap-1.5">
        <span class="text-[#646A73]">北京时间</span>
        <input v-model="dailyTime" type="time" class="px-2 py-1 rounded border border-[#DEE0E3] bg-white" />
      </div>
      <button type="submit" class="w-full py-1.5 rounded bg-[#00B96B] hover:bg-[#009A58] text-white font-medium">保存并启用（2秒级精度）</button>
    </form>

    <div v-for="j in jobs" :key="j.id" class="p-2 rounded-lg border border-[#E5E6EB] bg-white space-y-1">
      <div class="flex items-center justify-between gap-1.5">
        <span class="font-medium text-[#1F2329] truncate">{{ j.title }}</span>
        <span class="px-1.5 py-0.5 rounded text-[10px] shrink-0" :class="j.enabled ? 'bg-[#E8F8E5] text-[#237804]' : 'bg-[#F2F3F5] text-[#8F959E]'">{{ j.enabled ? '运行中' : (j.last_status === 'ok' ? '已完成' : '已暂停') }}</span>
      </div>
      <div class="flex items-center justify-between text-[10px] text-[#8F959E]">
        <span>{{ scheduleLabel(j) }} · {{ destinationLabel(j) }}</span>
        <div class="flex items-center gap-1">
          <button title="立即执行" class="p-0.5 text-[#3370FF] hover:bg-[#EBF2FF] rounded" @click="runNow(j)"><Zap class="w-3 h-3" /></button>
          <button :title="j.enabled ? '暂停' : '启用'" class="p-0.5 hover:text-[#1F2329]" @click="toggleEnabled(j)">
            <Pause v-if="j.enabled" class="w-3 h-3" /><Play v-else class="w-3 h-3" />
          </button>
          <button title="删除" class="p-0.5 hover:text-[#F54A45]" @click="removeJob(j)"><Trash2 class="w-3 h-3" /></button>
        </div>
      </div>
      <div v-if="j.last_status === 'error' && j.last_error" class="text-[10px] text-[#CF1322] bg-[#FEECEB] px-1.5 py-0.5 rounded truncate" :title="j.last_error">{{ j.last_error }}</div>
    </div>
  </div>
</template>
