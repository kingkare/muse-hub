<script setup lang="ts">
import { computed, ref } from 'vue'
import { ShieldCheck, ChevronDown, ChevronUp } from 'lucide-vue-next'

const props = defineProps<{
  content: string
  time?: string
}>()

const expanded = ref(false)

const body = computed(() => props.content.replace(/^🛡️\s*YOLO\s*自动放行[：:]\s*/i, '').trim())

const summary = computed(() => {
  const siteMatch = body.value.match(/Website:\s*([^\s\n]+)/i) || body.value.match(/https?:\/\/([^/\s\n]+)/i)
  if (siteMatch) return `访问 ${siteMatch[1]}`
  const firstLine = body.value.split('\n')[0]?.trim() || '操作已放行'
  return firstLine.length > 36 ? `${firstLine.slice(0, 36)}…` : firstLine
})
</script>

<template>
  <div class="flex flex-col items-center py-0.5 select-none">
    <button
      type="button"
      class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#F0FBF4] hover:bg-[#E3F7EA] border border-[#C6EED3] text-[11px] text-[#1F7A3E] transition max-w-full"
      @click="expanded = !expanded"
    >
      <ShieldCheck class="w-3.5 h-3.5 text-[#2EA121] shrink-0" />
      <span class="font-medium shrink-0">YOLO 自动放行</span>
      <span class="text-[#3C6E4D] truncate max-w-[200px] sm:max-w-[300px]">· {{ summary }}</span>
      <span v-if="time" class="text-[#7AA387] text-[10px] shrink-0">{{ time }}</span>
      <ChevronUp v-if="expanded" class="w-3 h-3 text-[#5C8D6B] shrink-0" />
      <ChevronDown v-else class="w-3 h-3 text-[#5C8D6B] shrink-0" />
    </button>
    <div
      v-if="expanded"
      class="mt-1.5 w-full max-w-[440px] px-3 py-2 rounded-lg bg-white border border-[#DCE5E0] shadow-sm text-[11px] text-[#4E5969] whitespace-pre-wrap break-words leading-relaxed text-left select-text"
    >
      {{ body }}
    </div>
  </div>
</template>
