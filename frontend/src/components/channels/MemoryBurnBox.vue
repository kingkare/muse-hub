<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Flame, CheckSquare, Square, ChevronDown, ChevronRight } from 'lucide-vue-next'
import { channelApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, ContextItemOut } from '@/types/muse'

const props = defineProps<{
  channelId: number | null
  pinnedItems: ContextItemOut[]
  hasSummary: boolean
  agents: AgentOut[]
}>()

const emit = defineEmits<{ (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void }>()

const open = ref(false)
const burning = ref(false)
const selectedItemIds = ref<number[]>([])
const includeSummary = ref(true)
const selectedAgentIds = ref<number[]>([])
const targetFile = ref<'MEMORY.md' | 'USER.md'>('MEMORY.md')
const backupBeforeBurn = ref(true)

const directAgents = computed(() => props.agents.filter((a) => a.transport === 'muse_direct' && a.has_muse_cookie))

watch([open, () => props.pinnedItems.length, () => directAgents.value.length], () => {
  if (!open.value) return
  if (selectedItemIds.value.length === 0 && props.pinnedItems.length > 0) {
    selectedItemIds.value = props.pinnedItems.map((i) => i.id)
  }
  if (selectedAgentIds.value.length === 0 && directAgents.value.length > 0) {
    selectedAgentIds.value = directAgents.value.map((a) => a.id)
  }
})

function toggleId(list: number[], id: number): number[] {
  return list.includes(id) ? list.filter((x) => x !== id) : [...list, id]
}

function selectAllItems() {
  selectedItemIds.value = props.pinnedItems.map((i) => i.id)
  includeSummary.value = props.hasSummary
}

async function runBurn() {
  if (!props.channelId || burning.value) return
  if (!selectedItemIds.value.length && !(includeSummary.value && props.hasSummary)) {
    emit('toast', { text: '请至少勾选一条记忆或历史摘要', tone: 'error' })
    return
  }
  if (!selectedAgentIds.value.length) {
    emit('toast', { text: '请至少选择一个目标 Muse 成员', tone: 'error' })
    return
  }
  burning.value = true
  try {
    const res = await channelApi.burnMemory(props.channelId, {
      item_ids: selectedItemIds.value,
      include_summary: includeSummary.value && props.hasSummary,
      agent_ids: selectedAgentIds.value,
      target_file: targetFile.value,
      backup_before_burn: backupBeforeBurn.value,
    })
    const ok = res.burned_agent_ids.length
    const fail = res.failed.length
    const bk = res.backups?.length ? `（已自动备份 ${res.backups.length} 份到 VM backups/）` : ''
    emit('toast', {
      text: `已将 ${res.item_count} 条记忆烧录到 ${ok} 个 Muse 的 ${res.target_file}${bk}` + (fail ? `，${fail} 个失败` : ''),
      tone: fail ? 'info' : 'success',
    })
    open.value = false
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '烧录到 VM 失败', tone: 'error' })
  } finally {
    burning.value = false
  }
}
</script>

<template>
  <div v-if="directAgents.length > 0" class="rounded-lg border border-[#FFD591] bg-[#FFFBE6] overflow-hidden">
    <button type="button" class="w-full px-3 py-2 flex items-center justify-between gap-2 text-left" @click="open = !open">
      <span class="font-semibold text-[#AD4E00] inline-flex items-center gap-1.5">
        <Flame class="w-3.5 h-3.5 text-[#FA8C16]" />烧录到 VM 原生记忆 (MEMORY.md)
      </span>
      <ChevronDown v-if="open" class="w-3.5 h-3.5 text-[#AD4E00]" />
      <ChevronRight v-else class="w-3.5 h-3.5 text-[#AD4E00]" />
    </button>

    <div v-if="open" class="px-3 pb-3 pt-1.5 border-t border-[#FFE7BA] space-y-2.5 text-[11px]">
      <div class="flex items-center justify-between gap-2">
        <span class="text-[#646A73] font-medium">1. 勾选要烧录的内容</span>
        <button type="button" class="text-[#3370FF] hover:underline" @click="selectAllItems">全选</button>
      </div>
      <div class="space-y-1 max-h-28 overflow-y-auto feishu-scroll">
        <label v-for="item in pinnedItems" :key="item.id" class="flex items-start gap-1.5 cursor-pointer text-[#1F2329]">
          <input type="checkbox" :checked="selectedItemIds.includes(item.id)" class="mt-0.5" @change="selectedItemIds = toggleId(selectedItemIds, item.id)" />
          <span class="line-clamp-1">{{ item.content }}</span>
        </label>
        <label v-if="hasSummary" class="flex items-center gap-1.5 cursor-pointer text-[#4338CA] font-medium">
          <input v-model="includeSummary" type="checkbox" />
          <span>包含本频道结构化历史摘要</span>
        </label>
        <p v-if="!pinnedItems.length && !hasSummary" class="text-[#8F959E]">暂无可烧录记忆，请先保存记忆或点击下方「提炼」</p>
      </div>

      <div class="space-y-1">
        <div class="flex items-center justify-between gap-2">
          <span class="text-[#646A73] font-medium">2. 选择目标 Muse（安全追加，不覆盖原有记忆）</span>
          <select v-model="targetFile" class="border border-[#DEE0E3] rounded px-1.5 py-0.5 bg-white text-[10px]">
            <option value="MEMORY.md">MEMORY.md</option>
            <option value="USER.md">USER.md</option>
          </select>
        </div>
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="a in directAgents"
            :key="a.id"
            type="button"
            class="px-2 py-0.5 rounded-full border inline-flex items-center gap-1 transition"
            :class="selectedAgentIds.includes(a.id) ? 'bg-[#3370FF] border-[#3370FF] text-white font-medium' : 'bg-white border-[#DEE0E3] text-[#4E5969]'"
            @click="selectedAgentIds = toggleId(selectedAgentIds, a.id)"
          >
            <CheckSquare v-if="selectedAgentIds.includes(a.id)" class="w-3 h-3" /><Square v-else class="w-3 h-3" />
            {{ a.display_name }}
          </button>
        </div>
      </div>

      <label class="flex items-center gap-1.5 cursor-pointer text-[#646A73]">
        <input v-model="backupBeforeBurn" type="checkbox" />
        <span>烧录前自动备份原文件到 VM <code class="px-1 bg-white rounded border">your_files/backups/</code></span>
      </label>

      <button
        type="button"
        :disabled="burning"
        class="w-full py-1.5 rounded-md bg-[#FA8C16] hover:bg-[#D46B08] disabled:opacity-50 text-white font-medium"
        @click="runBurn"
      >
        {{ burning ? '正在安全写入 VM...' : `一键烧录到 ${selectedAgentIds.length} 个 Muse 的 ${targetFile}` }}
      </button>
    </div>
  </div>
</template>
