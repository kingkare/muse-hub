<script setup lang="ts">
import { computed } from 'vue'
import { X } from 'lucide-vue-next'
import ChannelFilesPane from '@/components/channels/ChannelFilesPane.vue'
import ChannelMemoryPane from '@/components/channels/ChannelMemoryPane.vue'
import TaskBoardPanel from '@/components/tasks/TaskBoardPanel.vue'
import type { AgentOut, ChannelOut, ContextBundleOut, MessageOut, MuseNativeTaskOut, TaskOut } from '@/types/muse'

const props = defineProps<{
  open: boolean; activeTab: 'tasks' | 'ctx' | 'files'; channelId: number | null; tasks: TaskOut[]; museNativeTasks: MuseNativeTaskOut[];
  museNativeLoading: boolean; agents: AgentOut[]; channels: ChannelOut[]; messages: MessageOut[]; contextBundle: ContextBundleOut | null; focusTaskId?: number | null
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

const activeHubCount = computed(() => props.tasks.filter((t) => ['pending', 'running', 'waiting_human'].includes(t.status)).length)
const activeNativeCount = computed(() => props.museNativeTasks.filter((m) => m.enabled).length)
const activeTotalCount = computed(() => activeHubCount.value + activeNativeCount.value)
const mediaCount = computed(() => props.messages.reduce((n, m) => n + (m.meta?.attachments?.length || 0), 0))
const memoryCount = computed(() => (props.contextBundle?.tier1 || []).filter((i) => i.kind !== 'thread_summary').length)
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

    <TaskBoardPanel
      v-if="activeTab === 'tasks'"
      :channel-id="channelId"
      :tasks="tasks"
      :muse-native-tasks="museNativeTasks"
      :muse-native-loading="museNativeLoading"
      :agents="agents"
      :channels="channels"
      :focus-task-id="focusTaskId"
      @toast="emit('toast', $event)"
      @cancel-task="emit('cancelTask', $event)"
      @reassign-task="emit('reassignTask', $event)"
      @refresh-muse-tasks="emit('refreshMuseTasks')"
      @control-muse-task="emit('controlMuseTask', $event)"
      @clear-expired-muse-tasks="emit('clearExpiredMuseTasks', $event)"
    />

    <ChannelFilesPane v-else-if="activeTab === 'files'" :messages="messages" @preview-image="emit('previewImage', $event)" @jump-message="emit('jumpMessage', $event)" />
    <ChannelMemoryPane v-else :channel-id="channelId" :context-bundle="contextBundle" :agents="agents" @pin-context="emit('pinContext', $event)" @delete-context="emit('deleteContext', $event)" @refresh-context="emit('refreshContext')" @toast="emit('toast', $event)" />
  </aside>
</template>
