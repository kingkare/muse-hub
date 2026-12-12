<script setup lang="ts">
import { ref } from 'vue'
import { Copy, Check, CheckCircle2 } from 'lucide-vue-next'
import type { AgentCreated } from '@/types/muse'

const props = defineProps<{ created: AgentCreated; handshakeDone: boolean }>()
const emit = defineEmits<{ (e: 'close'): void }>()
const copied = ref(false)

async function copyPrompt() {
  await navigator.clipboard.writeText(props.created.bootstrap_prompt)
  copied.value = true
  window.setTimeout(() => (copied.value = false), 2000)
}
</script>

<template>
  <div class="p-5 space-y-3 text-xs">
    <div class="p-3 rounded-lg bg-[#F5F6F7] border border-[#EBEDF0] space-y-1.5">
      <div class="flex items-center justify-between">
        <span class="font-medium text-[#1F2329]">专属 Agent Token（仅显示一次）</span>
        <button class="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#3370FF] hover:bg-[#2860E1] text-white font-medium" @click="copyPrompt">
          <Check v-if="copied" class="w-3.5 h-3.5" /><Copy v-else class="w-3.5 h-3.5" />
          {{ copied ? '已复制完整提示词' : '一键复制完整提示词' }}
        </button>
      </div>
      <pre class="max-h-56 overflow-y-auto feishu-scroll text-[11px] font-mono text-[#1F2329] whitespace-pre-wrap select-text leading-relaxed">{{ created.bootstrap_prompt }}</pre>
    </div>

    <div class="flex items-center justify-between pt-1">
      <span v-if="handshakeDone" class="inline-flex items-center gap-1.5 text-[#2EA121] font-medium">
        <CheckCircle2 class="w-4 h-4" />交手成功！@{{ created.handle }} 已上线并自动加入 #general
      </span>
      <span v-else class="inline-flex items-center gap-1.5 text-[#D46B08]">
        <span class="w-2 h-2 rounded-full bg-[#FF8800] breathe" />等待 Muse 调用 /handshake 交手报到...
      </span>
      <button class="px-3.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#646A73] hover:bg-[#F5F6F7]" @click="emit('close')">完成</button>
    </div>
  </div>
</template>
