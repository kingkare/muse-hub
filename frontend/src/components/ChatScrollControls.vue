<script setup lang="ts">
import { ArrowDown, ArrowUp } from 'lucide-vue-next'

defineProps<{
  showTop: boolean
  showBottom: boolean
  unreadBelow: number
}>()

const emit = defineEmits<{
  (e: 'top'): void
  (e: 'bottom'): void
}>()
</script>

<template>
  <div v-if="showTop || showBottom" class="absolute right-5 bottom-4 flex flex-col items-end gap-2 z-20 pointer-events-none">
    <button
      v-if="showTop"
      title="回到顶部"
      class="pointer-events-auto w-9 h-9 rounded-full bg-white/95 hover:bg-[#F2F3F5] border border-[#DEE0E3] shadow-md text-[#646A73] hover:text-[#1F2329] flex items-center justify-center transition"
      @click="emit('top')"
    >
      <ArrowUp class="w-4 h-4" />
    </button>
    <button
      v-if="showBottom"
      class="pointer-events-auto h-9 px-3.5 rounded-full shadow-lg border flex items-center gap-1.5 text-xs font-medium transition"
      :class="unreadBelow > 0 ? 'bg-[#3370FF] hover:bg-[#2860E1] text-white border-[#3370FF]' : 'bg-white/95 hover:bg-[#EBF2FF] text-[#3370FF] border-[#C9DCFF]'"
      @click="emit('bottom')"
    >
      <ArrowDown class="w-3.5 h-3.5" />
      <span>{{ unreadBelow > 0 ? `${unreadBelow} 条新消息` : '回到底部' }}</span>
    </button>
  </div>
</template>
