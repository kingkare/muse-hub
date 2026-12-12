<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { AlertTriangle, ChevronDown, ChevronUp, Monitor, Square } from 'lucide-vue-next'
import { channelApi } from '@/api/endpoints'
import type { AgentOut, LiveRunItemOut } from '@/types/muse'

const props = defineProps<{ channelId: number | null; thinkingMembers: AgentOut[] }>()
const emit = defineEmits<{ (e: 'openVmScreen'): void; (e: 'stopGenerating', agentId?: number): void }>()

const liveItems = ref<LiveRunItemOut[]>([])
const drawerOpen = ref(false)
const expandedRunId = ref<number | null>(null)
const tickSec = ref(0)
let pollTimer: number | null = null
let tickTimer: number | null = null
let settleTimer: number | null = null
let reqSeq = 0

interface DisplayRow {
  key: string
  runId: number | null
  agentId: number
  handle: string
  step: string
  elapsed: number | null
  stalled: boolean
  queuedExtra: number
  recentSteps: LiveRunItemOut['recent_steps']
}

const rows = computed<DisplayRow[]>(() => {
  if (liveItems.value.length > 0) {
    const byAgent = new Map<number, { primary: LiveRunItemOut; extra: number }>()
    for (const item of liveItems.value) {
      const prev = byAgent.get(item.agent_id)
      if (!prev) byAgent.set(item.agent_id, { primary: item, extra: 0 })
      else if (prev.primary.status === 'queued' && item.status !== 'queued') byAgent.set(item.agent_id, { primary: item, extra: prev.extra + 1 })
      else prev.extra += 1
    }
    return [...byAgent.values()].map(({ primary, extra }) => ({
      key: `run-${primary.run_id}`,
      runId: primary.run_id,
      agentId: primary.agent_id,
      handle: primary.handle,
      step: primary.current_step || '正在处理中',
      elapsed: primary.elapsed_seconds + tickSec.value,
      stalled: primary.stalled,
      queuedExtra: extra,
      recentSteps: primary.recent_steps || [],
    }))
  }
  return props.thinkingMembers.map((a) => ({
    key: `ag-${a.id}`,
    runId: null,
    agentId: a.id,
    handle: a.handle,
    step: a.current_step || '正在思考回复',
    elapsed: null,
    stalled: false,
    queuedExtra: 0,
    recentSteps: [],
  }))
})

const hasActive = computed(() => rows.value.length > 0)
const anyStalled = computed(() => rows.value.some((r) => r.stalled))
const previewRows = computed(() => rows.value.slice(0, 3))
const overflowCount = computed(() => Math.max(0, rows.value.length - 3))

function clearTimers() {
  if (pollTimer !== null) { window.clearInterval(pollTimer); pollTimer = null }
  if (tickTimer !== null) { window.clearInterval(tickTimer); tickTimer = null }
  if (settleTimer !== null) { window.clearTimeout(settleTimer); settleTimer = null }
}

function ensurePolling() {
  const shouldPoll = Boolean(props.channelId && (props.thinkingMembers.length > 0 || liveItems.value.length > 0))
  if (!shouldPoll) { clearTimers(); drawerOpen.value = false; return }
  if (pollTimer === null) pollTimer = window.setInterval(fetchLive, 2200)
  if (tickTimer === null) tickTimer = window.setInterval(() => { tickSec.value += 1 }, 1000)
}

async function fetchLive() {
  const cid = props.channelId
  const seq = ++reqSeq
  if (!cid) { liveItems.value = []; ensurePolling(); return }
  try {
    const res = await channelApi.liveStatus(cid)
    if (seq !== reqSeq || cid !== props.channelId) return
    liveItems.value = res.items || []
    tickSec.value = 0
    ensurePolling()
  } catch {
    // ignore transient poll errors
  }
}

watch(
  () => [props.channelId, props.thinkingMembers.map((a) => `${a.id}:${a.status}:${a.current_step}`).join(',')],
  () => {
    fetchLive()
    ensurePolling()
    if (settleTimer !== null) window.clearTimeout(settleTimer)
    if (props.channelId && props.thinkingMembers.length === 0 && liveItems.value.length > 0) {
      settleTimer = window.setTimeout(fetchLive, 450)
    }
  },
  { immediate: true },
)

onUnmounted(clearTimers)

function stepText(step: LiveRunItemOut['recent_steps'][number]): string {
  const d = step.detail || {}
  return String(d.current_step || d.text || d.status || step.kind || '')
}
</script>

<template>
  <div v-if="hasActive" class="relative border-t border-[#E6EAF2] shrink-0 text-xs" :class="anyStalled ? 'bg-[#FFF8EB]' : 'bg-[#F7F9FF]'">
    <!-- 展开后的滚动详情浮层（几十个 Agent 也只占固定高度） -->
    <div v-if="drawerOpen" class="border-b border-[#E6EAF2] bg-white px-3 sm:px-5 py-2 max-h-48 overflow-y-auto feishu-scroll divide-y divide-[#F2F3F5]">
      <div v-for="row in rows" :key="row.key" class="py-1.5 first:pt-0 last:pb-0 space-y-1">
        <div class="flex items-center justify-between gap-2">
          <button
            type="button"
            class="flex items-center gap-1.5 min-w-0 flex-1 text-left"
            @click="row.runId && (expandedRunId = expandedRunId === row.runId ? null : row.runId)"
          >
            <span class="w-1.5 h-1.5 rounded-full shrink-0" :class="row.stalled ? 'bg-[#FA8C16]' : 'bg-[#3370FF] animate-pulse'" />
            <span class="font-medium text-[#1F2329] shrink-0">@{{ row.handle }}</span>
            <span v-if="row.queuedExtra > 0" class="px-1 rounded bg-[#F2F3F5] text-[#646A73] text-[10px] shrink-0">+{{ row.queuedExtra }} 排队</span>
            <span class="truncate" :class="row.stalled ? 'text-[#AD4E00] font-medium' : 'text-[#4E5969]'">{{ row.step }}</span>
          </button>
          <div class="flex items-center gap-1.5 shrink-0">
            <span v-if="row.elapsed !== null" class="text-[10px] font-mono text-[#8F959E]">{{ row.elapsed }}s</span>
            <button type="button" class="px-1.5 py-0.5 rounded text-[11px] text-[#F54A45] hover:bg-[#FEECEB]" @click="emit('stopGenerating', row.agentId)">停止</button>
          </div>
        </div>
        <div v-if="row.runId && expandedRunId === row.runId && row.recentSteps.length" class="pl-3 space-y-0.5 text-[11px] text-[#8F959E] max-h-24 overflow-y-auto feishu-scroll">
          <div v-for="s in row.recentSteps" :key="s.id" class="flex items-center justify-between gap-2">
            <span class="truncate">{{ s.step_no }}. {{ stepText(s) }}</span>
            <span class="text-[10px] shrink-0">{{ s.kind }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 始终单行紧凑状态条（~34px 高） -->
    <div class="h-9 px-3 sm:px-5 flex items-center justify-between gap-2">
      <button type="button" class="flex items-center gap-2 min-w-0 flex-1 text-left" @click="drawerOpen = !drawerOpen">
        <AlertTriangle v-if="anyStalled" class="w-3.5 h-3.5 text-[#D46B08] shrink-0" />
        <span v-else class="w-2 h-2 rounded-full bg-[#3370FF] animate-pulse shrink-0" />

        <template v-if="rows.length === 1">
          <span class="font-medium text-[#1F2329] shrink-0">@{{ rows[0].handle }}</span>
          <span class="truncate" :class="rows[0].stalled ? 'text-[#AD4E00] font-medium' : 'text-[#4E5969]'">{{ rows[0].step }}</span>
          <span v-if="rows[0].elapsed !== null" class="px-1.5 py-0.5 rounded text-[10px] font-mono shrink-0" :class="rows[0].stalled ? 'bg-[#FFE7BA] text-[#AD4E00]' : 'bg-[#E8F0FF] text-[#3370FF]'">{{ rows[0].elapsed }}s</span>
        </template>

        <template v-else>
          <span class="px-1.5 py-0.5 rounded-full text-[11px] font-medium shrink-0" :class="anyStalled ? 'bg-[#FFE7BA] text-[#AD4E00]' : 'bg-[#E8F0FF] text-[#3370FF]'">
            {{ rows.length }} 位执行中
          </span>
          <span class="truncate text-[#4E5969]">
            <template v-for="(r, idx) in previewRows" :key="r.key">
              <span v-if="idx > 0" class="mx-1 text-[#C9CDD4]">·</span>
              <span class="font-medium text-[#1F2329]">@{{ r.handle }}</span>
              <span v-if="r.elapsed !== null" class="ml-0.5 font-mono text-[11px] text-[#8F959E]">{{ r.elapsed }}s</span>
            </template>
            <span v-if="overflowCount > 0" class="ml-1 text-[#3370FF] font-medium">+{{ overflowCount }}</span>
          </span>
        </template>

        <ChevronUp v-if="drawerOpen" class="w-3.5 h-3.5 text-[#8F959E] shrink-0" />
        <ChevronDown v-else class="w-3.5 h-3.5 text-[#8F959E] shrink-0" />
      </button>

      <div class="flex items-center gap-1.5 shrink-0">
        <button v-if="anyStalled" type="button" class="px-2 py-0.5 rounded bg-[#3370FF] hover:bg-[#2860E1] text-white text-[11px] font-medium inline-flex items-center gap-1" @click="emit('openVmScreen')">
          <Monitor class="w-3 h-3" />看 VM
        </button>
        <button type="button" class="px-2 py-0.5 rounded border border-[#FECACA] bg-white hover:bg-[#FEECEB] text-[#F54A45] text-[11px] font-medium inline-flex items-center gap-1" @click="emit('stopGenerating')">
          <Square class="w-2.5 h-2.5 fill-current" />{{ rows.length > 1 ? '全部停止' : '停止' }}
        </button>
      </div>
    </div>
  </div>
</template>
