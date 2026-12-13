<script setup lang="ts">
import { Bot, Hand, MessageSquare, SlidersHorizontal } from 'lucide-vue-next'

const props = defineProps<{ active: boolean; isUserControl: boolean; busy: boolean; chatOpen: boolean }>()
const emit = defineEmits<{ takeover: []; release: []; toggleChat: []; openTools: [] }>()

function onPrimary() {
  if (props.isUserControl) emit('release')
  else emit('takeover')
}
</script>

<template>
  <div class="lg:hidden fixed inset-x-0 bottom-0 z-20 pointer-events-none">
    <div class="h-24 bg-gradient-to-t from-black/80 via-black/35 to-transparent" />
    <div class="absolute inset-x-0 bottom-0 px-4 pb-[max(env(safe-area-inset-bottom),10px)]">
      <div class="pointer-events-auto mx-auto max-w-[420px] h-[58px] rounded-2xl bg-[#151B27]/95 backdrop-blur-md border border-white/10 shadow-2xl flex items-center justify-around px-2">
        <button
          :disabled="!active || busy"
          class="h-11 min-w-[112px] px-3 rounded-xl text-white text-[12px] font-medium flex items-center justify-center gap-1.5 disabled:opacity-45 active:scale-95 transition"
          :class="isUserControl ? 'bg-[#00B96B]' : 'bg-[#3370FF]'"
          @click="onPrimary"
        >
          <Bot v-if="isUserControl" class="w-4 h-4" />
          <Hand v-else class="w-4 h-4" />
          {{ isUserControl ? '交还给 Muse' : '接管控制' }}
        </button>
        <button class="h-11 px-3 rounded-xl flex flex-col items-center justify-center gap-0.5 text-[10px] transition" :class="chatOpen ? 'bg-white/10 text-[#8AB4FF]' : 'text-white/70 active:bg-white/10'" @click="emit('toggleChat')">
          <MessageSquare class="w-[18px] h-[18px]" />
          对话
        </button>
        <button class="h-11 px-3 rounded-xl flex flex-col items-center justify-center gap-0.5 text-[10px] text-white/70 active:bg-white/10 transition" @click="emit('openTools')">
          <SlidersHorizontal class="w-[18px] h-[18px]" />
          工具
        </button>
      </div>
    </div>
  </div>
</template>
