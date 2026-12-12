<script setup lang="ts">
import { ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { agentApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { MetaSessionItem } from '@/types/muse'

const props = defineProps<{
  agentId: number | null
  sessionMode: 'side_chat' | 'main' | 'custom'
  proactiveTarget: 'dm' | 'general' | 'off'
  museSessionId: string
}>()

const emit = defineEmits<{
  (e: 'update:sessionMode', val: 'side_chat' | 'main' | 'custom'): void
  (e: 'update:proactiveTarget', val: 'dm' | 'general' | 'off'): void
  (e: 'update:museSessionId', val: string): void
}>()

const sessions = ref<MetaSessionItem[]>([])
const loading = ref(false)
const err = ref('')

async function pullOfficialSessions() {
  if (!props.agentId || loading.value) return
  loading.value = true
  err.value = ''
  try {
    const res = await agentApi.listMetaSessions(props.agentId)
    sessions.value = res.sessions || []
    if (sessions.value.length && !props.museSessionId) {
      emit('update:museSessionId', sessions.value[0].session_id)
    }
  } catch (e) {
    err.value = e instanceof ApiError ? e.message : '拉取官方会话失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="p-2.5 rounded-lg border border-[#E4E7EE] bg-[#FAFAFB] space-y-2">
    <div class="grid grid-cols-2 gap-2.5">
      <div class="space-y-1">
        <label class="text-[#646A73] font-medium">会话隔离模式</label>
        <select
          :value="sessionMode"
          class="w-full px-2.5 py-1.5 rounded-md border border-[#DEE0E3] bg-white"
          @change="emit('update:sessionMode', ($event.target as HTMLSelectElement).value as 'side_chat' | 'main' | 'custom')"
        >
          <option value="side_chat">独立旁聊（推荐·主会话零污染）</option>
          <option value="main">直连官方主会话</option>
          <option value="custom">接管指定官方旁聊</option>
        </select>
      </div>
      <div class="space-y-1">
        <label class="text-[#646A73] font-medium">主动提醒去向</label>
        <select
          :value="proactiveTarget"
          class="w-full px-2.5 py-1.5 rounded-md border border-[#DEE0E3] bg-white"
          @change="emit('update:proactiveTarget', ($event.target as HTMLSelectElement).value as 'dm' | 'general' | 'off')"
        >
          <option value="dm">1v1 单聊（推荐·不吵群）</option>
          <option value="general">推送到 #general 群</option>
          <option value="off">关闭主会话推送同步</option>
        </select>
      </div>
    </div>

    <div v-if="sessionMode === 'custom'" class="space-y-1.5 pt-1 border-t border-[#EBEDF0]">
      <div class="flex items-center justify-between gap-2">
        <span class="text-[11px] text-[#646A73]">选择或填入官方 Meta 会话 ID（无缝接管旧对话）</span>
        <button v-if="agentId" type="button" :disabled="loading" class="inline-flex items-center gap-1 text-[11px] text-[#3370FF] hover:underline" @click="pullOfficialSessions">
          <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': loading }" />{{ loading ? '拉取中...' : '拉取官方会话' }}
        </button>
      </div>
      <select
        v-if="sessions.length"
        :value="museSessionId"
        class="w-full px-2.5 py-1.5 rounded-md border border-[#BFD5FF] bg-white text-[11px]"
        @change="emit('update:museSessionId', ($event.target as HTMLSelectElement).value)"
      >
        <option v-for="s in sessions" :key="s.session_id" :value="s.session_id">
          {{ s.is_primary ? '[主会话] ' : '[旁聊] ' }}{{ s.title }}{{ s.snippet ? ` — ${s.snippet.slice(0, 32)}` : '' }}
        </option>
      </select>
      <input
        :value="museSessionId"
        placeholder="输入或从上方拉取 Meta session_id"
        class="w-full px-2.5 py-1.5 rounded-md border border-[#DEE0E3] bg-white font-mono text-[11px]"
        @input="emit('update:museSessionId', ($event.target as HTMLInputElement).value)"
      />
      <p v-if="err" class="text-[11px] text-[#F54A45]">{{ err }}</p>
    </div>
  </div>
</template>
