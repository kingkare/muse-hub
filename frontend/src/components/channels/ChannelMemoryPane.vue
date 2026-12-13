<script setup lang="ts">
import { computed, ref } from 'vue'
import { Pin, Trash2, Sparkles, ChevronDown, ChevronRight, Layers, Pencil, RefreshCw, History, Check, X } from 'lucide-vue-next'
import { channelApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import MemoryBurnBox from '@/components/channels/MemoryBurnBox.vue'
import type { AgentOut, ContextBundleOut, ContextItemOut } from '@/types/muse'

const props = defineProps<{ channelId: number | null; contextBundle: ContextBundleOut | null; agents: AgentOut[] }>()

const emit = defineEmits<{
  (e: 'pinContext', payload: { content: string; kind: 'decision' | 'fact' }): void
  (e: 'deleteContext', itemId: number): void
  (e: 'refreshContext'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

const pinContent = ref('')
const pinKind = ref<'decision' | 'fact'>('decision')
const summaryExpanded = ref(false)
const summarizing = ref(false)
const historyOpen = ref(false)
const historyItems = ref<ContextItemOut[]>([])
const editingId = ref<number | null>(null)
const editText = ref('')
const editKind = ref<'decision' | 'fact'>('decision')

const pinnedItems = computed(() =>
  (props.contextBundle?.tier1 || []).filter((item) => item.kind !== 'thread_summary'),
)

function startEdit(item: ContextItemOut) {
  editingId.value = item.id
  editText.value = item.content
  editKind.value = item.kind === 'fact' ? 'fact' : 'decision'
}

async function saveEdit() {
  if (!props.channelId || !editingId.value || !editText.value.trim()) return
  try {
    await channelApi.updateContext(props.channelId, editingId.value, { content: editText.value.trim(), kind: editKind.value })
    editingId.value = null
    emit('toast', { text: '记忆已更新', tone: 'success' })
    emit('refreshContext')
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '修改记忆失败', tone: 'error' })
  }
}

async function runSummarize() {
  if (!props.channelId || summarizing.value) return
  summarizing.value = true
  try {
    await channelApi.summarizeContext(props.channelId)
    summaryExpanded.value = true
    emit('toast', { text: '已重新提炼结构化历史摘要', tone: 'success' })
    emit('refreshContext')
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '提炼摘要失败', tone: 'error' })
  } finally {
    summarizing.value = false
  }
}

async function toggleHistory() {
  historyOpen.value = !historyOpen.value
  if (historyOpen.value && props.channelId) {
    try { historyItems.value = (await channelApi.contextHistory(props.channelId)).items || [] } catch { historyItems.value = [] }
  }
}

function submitPin() {
  const val = pinContent.value.trim()
  if (!val) return
  emit('pinContext', { content: val, kind: pinKind.value })
  pinContent.value = ''
}

function kindLabel(kind: string): string {
  if (kind === 'decision') return '决策'
  if (kind === 'fact') return '事实'
  return kind
}
</script>

<template>
  <div class="flex-1 overflow-y-auto feishu-scroll p-3 space-y-3 text-xs">
    <MemoryBurnBox :channel-id="channelId" :pinned-items="pinnedItems" :has-summary="Boolean(contextBundle?.summary)" :agents="agents" @toast="emit('toast', $event)" />
    <!-- 手动新增长期记忆 -->
    <div class="p-3 rounded-lg border border-[#DCE5FA] bg-[#F8FAFF] space-y-2">
      <div class="font-medium text-[#1F2329] flex items-center gap-1.5">
        <Pin class="w-3.5 h-3.5 text-[#3370FF]" />钉选一条长期记忆 (Tier 1)
      </div>
      <textarea
        v-model="pinContent"
        rows="2"
        placeholder="写下拍板结论、规范或事实，自动注入本频道所有 Agent 上下文（也可直接在聊天消息上点 📌 一键钉选）"
        class="w-full p-2 rounded border border-[#DEE0E3] bg-white focus:outline-none focus:border-[#3370FF] resize-none text-[14px] sm:text-xs"
      />
      <div class="flex items-center justify-between gap-2">
        <select v-model="pinKind" class="border border-[#DEE0E3] rounded px-2 py-1 bg-white">
          <option value="decision">决策 / 规则</option>
          <option value="fact">长期事实</option>
        </select>
        <button
          :disabled="!pinContent.trim()"
          class="px-3 py-1 rounded bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-45 text-white font-medium whitespace-nowrap"
          @click="submitPin"
        >
          保存记忆
        </button>
      </div>
    </div>

    <!-- Tier 1 长期钉选列表（支持删除过期条目） -->
    <div class="p-3 rounded-lg border border-[#DEE0E3] bg-white space-y-2">
      <div class="flex items-center justify-between">
        <span class="font-semibold text-[#1F2329]">Tier 1 · 长期钉选记忆</span>
        <span class="px-1.5 py-0.5 rounded bg-[#EBF2FF] text-[#3370FF] text-[10px] font-medium">{{ pinnedItems.length }} 条</span>
      </div>
      <div v-if="pinnedItems.length === 0" class="py-3 text-center text-[#8F959E] leading-relaxed">
        暂无长期记忆 · 悬停任意聊天消息点 <b>📌</b> 即可一键沉淀
      </div>
      <div v-for="item in pinnedItems" :key="item.id" class="p-2.5 rounded-lg bg-[#F7F8FA] border border-[#EEF0F4] space-y-1 group">
        <div class="flex items-center justify-between gap-2 text-[11px]">
          <div class="flex items-center gap-1.5">
            <span class="px-1.5 py-0.5 rounded bg-[#EBF2FF] text-[#3370FF] font-medium">{{ kindLabel(item.kind) }}</span>
            <span class="text-[#8F959E]">{{ item.trust === 'high' ? '人工置顶' : '自动提取' }}</span>
          </div>
          <div class="flex items-center gap-0.5">
            <button title="编辑该条记忆" class="p-1 rounded text-[#8F959E] hover:text-[#3370FF] hover:bg-[#EBF2FF] transition" @click="startEdit(item)"><Pencil class="w-3 h-3" /></button>
            <button title="删除该条过期记忆" class="p-1 rounded text-[#8F959E] hover:text-[#F54A45] hover:bg-[#FEECEB] transition" @click="emit('deleteContext', item.id)"><Trash2 class="w-3 h-3" /></button>
          </div>
        </div>
        <div v-if="editingId === item.id" class="space-y-1.5 pt-1">
          <textarea v-model="editText" rows="2" class="w-full p-1.5 rounded border border-[#3370FF] bg-white text-xs resize-none focus:outline-none" />
          <div class="flex items-center justify-between gap-1.5">
            <select v-model="editKind" class="border border-[#DEE0E3] rounded px-1.5 py-0.5 bg-white text-[11px]"><option value="decision">决策</option><option value="fact">事实</option></select>
            <div class="flex gap-1">
              <button class="px-2 py-0.5 rounded bg-[#3370FF] text-white inline-flex items-center gap-0.5" @click="saveEdit"><Check class="w-3 h-3" />保存</button>
              <button class="px-1.5 py-0.5 rounded border border-[#DEE0E3] text-[#646A73]" @click="editingId = null"><X class="w-3 h-3" /></button>
            </div>
          </div>
        </div>
        <p v-else class="text-[#1F2329] leading-relaxed whitespace-pre-wrap break-words">{{ item.content }}</p>
      </div>
    </div>

    <!-- Tier 2 结构化历史摘要（支持一键重新提炼 & 历史版本回看） -->
    <div class="p-3 rounded-lg border border-[#DEE0E3] bg-white space-y-2">
      <div class="flex items-center justify-between gap-1.5">
        <button class="flex items-center gap-1 font-semibold text-[#1F2329] text-left" @click="summaryExpanded = !summaryExpanded">
          <ChevronDown v-if="summaryExpanded" class="w-3.5 h-3.5 text-[#8F959E]" />
          <ChevronRight v-else class="w-3.5 h-3.5 text-[#8F959E]" />
          <Sparkles class="w-3.5 h-3.5 text-[#7B61FF]" />
          <span>结构化历史摘要</span>
        </button>
        <div class="flex items-center gap-1 shrink-0">
          <button title="立即重新提炼要点" :disabled="summarizing" class="px-1.5 py-0.5 rounded border border-[#DCE5FA] text-[#3370FF] hover:bg-[#EBF2FF] inline-flex items-center gap-0.5 text-[10px]" @click="runSummarize">
            <RefreshCw class="w-2.5 h-2.5" :class="{ 'animate-spin': summarizing }" />提炼
          </button>
          <button title="查看历史摘要版本" class="p-1 rounded text-[#646A73] hover:text-[#3370FF] hover:bg-[#EBF2FF]" @click="toggleHistory"><History class="w-3 h-3" /></button>
          <button v-if="contextBundle?.summary" title="清除当前历史摘要" class="p-1 rounded text-[#8F959E] hover:text-[#F54A45] hover:bg-[#FEECEB]" @click="emit('deleteContext', contextBundle.summary!.id)"><Trash2 class="w-3 h-3" /></button>
        </div>
      </div>
      <div v-if="!contextBundle?.summary" class="text-[11px] text-[#8F959E]">暂无摘要，点击右上角「提炼」立即总结本频道阶段要点。</div>
      <p v-else-if="!summaryExpanded" class="text-[11px] text-[#8F959E] line-clamp-2 cursor-pointer" @click="summaryExpanded = true">{{ contextBundle.summary.content }}</p>
      <p v-else class="text-[11px] text-[#4E5969] leading-relaxed whitespace-pre-wrap break-words max-h-60 overflow-y-auto feishu-scroll bg-[#FAFAFB] p-2 rounded border border-[#EBEDF0]">{{ contextBundle.summary.content }}</p>
      <div v-if="historyOpen && historyItems.length > 1" class="pt-1.5 border-t border-[#EBEDF0] space-y-1.5 max-h-40 overflow-y-auto feishu-scroll">
        <div class="text-[10px] text-[#8F959E] font-medium">历史版本 ({{ historyItems.length }})</div>
        <div v-for="h in historyItems.slice(1)" :key="h.id" class="p-1.5 rounded bg-[#FAFAFB] border border-[#EBEDF0] text-[10px] text-[#646A73] whitespace-pre-wrap">{{ h.content }}</div>
      </div>
    </div>

    <!-- Tier 3 近期滑动上下文窗口 -->
    <div class="p-3 rounded-lg border border-[#EBEDF0] bg-[#FAFAFB] space-y-1">
      <div class="font-medium text-[#1F2329] flex items-center gap-1.5">
        <Layers class="w-3.5 h-3.5 text-[#646A73]" />Tier 3 · 近期对话滑动窗
      </div>
      <p class="text-[11px] text-[#646A73] leading-relaxed">
        当前载入最近 <b>{{ contextBundle?.tier3.length || 0 }}</b> 条消息作为短期记忆；每满 20 条自动压缩进上方历史摘要，不会无限撑爆上下文。
      </p>
    </div>
  </div>
</template>
