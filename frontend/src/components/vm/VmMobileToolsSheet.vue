<script setup lang="ts">
import { ClipboardPaste, ExternalLink, Power, RefreshCw, X } from 'lucide-vue-next'
import type { AgentOut, VmScreenStatusOut } from '@/types/muse'

defineProps<{ open: boolean; agent: AgentOut; session: VmScreenStatusOut | null; loading: boolean; sendingClip: boolean }>()
const clipText = defineModel<string>('clipText', { default: '' })
const emit = defineEmits<{ close: []; sendClipboard: []; selectWindow: [taskId: string]; reconnect: []; releaseClose: [] }>()
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="lg:hidden fixed inset-0 z-[80]">
      <div class="absolute inset-0 bg-black/35" @click="emit('close')" />
      <section class="absolute inset-x-0 bottom-0 max-h-[82dvh] rounded-t-[24px] bg-white shadow-2xl flex flex-col overflow-hidden overscroll-contain pb-[env(safe-area-inset-bottom)]">
        <div class="shrink-0 border-b border-[#EBEDF0]">
          <div class="pt-2 flex justify-center"><span class="w-10 h-1 rounded-full bg-[#DEE0E3]" /></div>
          <div class="px-4 pb-2.5 pt-1 flex items-center justify-between gap-2">
            <div>
              <p class="text-sm font-semibold text-[#1F2329]">VM 工具</p>
              <p class="text-[10px] text-[#8F959E]">@{{ agent.handle }} · 窗口、剪贴板与连接</p>
            </div>
            <button class="w-8 h-8 rounded-full flex items-center justify-center text-[#8F959E] active:bg-[#F2F3F5]" aria-label="关闭工具" @click="emit('close')">
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>

        <div class="flex-1 overflow-y-auto feishu-scroll px-4 py-4 space-y-5">
          <div v-if="(session?.tasks?.length || 0) > 1">
            <p class="text-[11px] font-semibold text-[#646A73] mb-2">浏览器窗口 ({{ session!.tasks!.length }})</p>
            <div class="space-y-1.5">
              <button
                v-for="(task, index) in session!.tasks"
                :key="task.task_id"
                class="w-full px-3 py-2.5 rounded-xl border flex items-center gap-2 text-left transition"
                :class="task.task_id === session?.task_id ? 'border-[#3370FF] bg-[#EBF2FF]' : 'border-[#EBEDF0] bg-[#FCFCFD] active:bg-[#F5F6F7]'"
                @click="emit('selectWindow', task.task_id)"
              >
                <span class="px-1.5 py-0.5 rounded text-[10px] shrink-0" :class="task.owner_kind === 'main_agent' ? 'bg-[#E8F0FF] text-[#3370FF]' : 'bg-[#F2F3F5] text-[#646A73]'">{{ task.owner_kind === 'main_agent' ? 'AI' : '手动' }}</span>
                <span class="flex-1 min-w-0 text-[12px] text-[#1F2329] truncate">{{ task.page_title || task.domain || `窗口 ${index + 1}` }}</span>
                <span v-if="task.task_id === session?.task_id" class="text-[10px] text-[#3370FF] shrink-0">当前</span>
              </button>
            </div>
          </div>

          <div>
            <p class="text-[11px] font-semibold text-[#646A73] mb-2">同步到 VM 剪贴板</p>
            <div class="flex items-center gap-2">
              <div class="flex-1 min-w-0 h-10 rounded-xl border border-[#D0D7E5] bg-[#F8FAFF] flex items-center gap-2 px-3 focus-within:border-[#3370FF] focus-within:bg-white">
                <ClipboardPaste class="w-4 h-4 text-[#3370FF] shrink-0" />
                <input v-model="clipText" type="text" placeholder="中文、网址或验证码" class="flex-1 min-w-0 bg-transparent outline-none text-[16px] text-[#1F2329] placeholder:text-[#A8B0BD]" />
              </div>
              <button :disabled="sendingClip || !clipText" class="h-10 px-3.5 rounded-xl bg-[#3370FF] disabled:opacity-45 text-white text-[12px] font-medium shrink-0 active:scale-95 transition" @click="emit('sendClipboard')">
                {{ sendingClip ? '写入中' : '写入' }}
              </button>
            </div>
            <p class="mt-1.5 text-[10px] text-[#8F959E]">写入后在 VM 画面输入框长按粘贴；支持中文。</p>
          </div>

          <div class="rounded-xl border border-[#EBEDF0] divide-y divide-[#F0F1F2] overflow-hidden">
            <button class="w-full h-11 px-3 flex items-center gap-2 text-[12px] text-[#1F2329] active:bg-[#F5F6F7]" @click="emit('reconnect')">
              <RefreshCw class="w-4 h-4 text-[#646A73]" :class="{ 'animate-spin': loading }" />重连画面
            </button>
            <a v-if="session?.vnc_url" :href="session.vnc_url" target="_blank" rel="noopener" class="w-full h-11 px-3 flex items-center gap-2 text-[12px] text-[#3370FF] active:bg-[#F5F6F7]">
              <ExternalLink class="w-4 h-4" />在新窗口打开
            </a>
            <button class="w-full h-11 px-3 flex items-center gap-2 text-[12px] text-[#F54A45] active:bg-[#FEECEB]" @click="emit('releaseClose')">
              <Power class="w-4 h-4" />结束并关闭 VM 浏览器
            </button>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>
