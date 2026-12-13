<script setup lang="ts">
import { X } from 'lucide-vue-next'
import VmSideChatPane from '@/components/vm/VmSideChatPane.vue'
import type { AgentOut } from '@/types/muse'

defineProps<{ open: boolean; agent: AgentOut; isUserControl: boolean; ownerName: string }>()
const emit = defineEmits<{
  close: []
  releaseBeforeSend: []
  previewImage: [url: string]
  toast: [payload: { text: string; tone: 'info' | 'success' | 'error' }]
}>()
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="lg:hidden fixed inset-0 z-[80]">
      <div class="absolute inset-0 bg-black/35" @click="emit('close')" />
      <section class="absolute inset-x-0 bottom-0 h-[78dvh] max-h-[720px] rounded-t-[24px] bg-[#FAFAFB] shadow-2xl flex flex-col overflow-hidden overscroll-contain pb-[env(safe-area-inset-bottom)]">
        <div class="shrink-0 bg-white border-b border-[#EBEDF0]">
          <div class="pt-2 flex justify-center"><span class="w-10 h-1 rounded-full bg-[#DEE0E3]" /></div>
          <div class="px-4 pb-2.5 pt-1 flex items-center justify-between gap-2">
            <div class="min-w-0">
              <p class="text-sm font-semibold text-[#1F2329] truncate">指挥 @{{ agent.handle }}</p>
              <p class="text-[10px] text-[#8F959E]">VM 画面在后台保持连接</p>
            </div>
            <button class="w-8 h-8 rounded-full flex items-center justify-center text-[#8F959E] active:bg-[#F2F3F5]" aria-label="关闭对话" @click="emit('close')">
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>
        <VmSideChatPane compact class="flex-1 min-h-0" :agent="agent" :is-user-control="isUserControl" :owner-name="ownerName" @release-before-send="emit('releaseBeforeSend')" @preview-image="emit('previewImage', $event)" @toast="emit('toast', $event)" />
      </section>
    </div>
  </Teleport>
</template>
