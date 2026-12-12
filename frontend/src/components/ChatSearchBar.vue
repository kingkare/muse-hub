<script setup lang="ts">
import { Search, ChevronUp, ChevronDown, X } from 'lucide-vue-next'

defineProps<{
  modelValue: string
  total: number
  cursor: number
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: string): void
  (e: 'step', delta: number): void
  (e: 'close'): void
}>()
</script>

<template>
  <div class="px-4 py-2 border-b border-[#EBEDF0] bg-[#F8FAFF] flex items-center gap-2 text-xs shrink-0">
    <Search class="w-3.5 h-3.5 text-[#3370FF] shrink-0" />
    <input
      :value="modelValue"
      type="text"
      autofocus
      placeholder="搜索本频道消息或发送者（Enter 下一条 / Esc 关闭）..."
      class="flex-1 bg-transparent text-[#1F2329] focus:outline-none"
      @input="emit('update:modelValue', ($event.target as HTMLInputElement).value)"
      @keydown.enter.exact.prevent="emit('step', 1)"
      @keydown.shift.enter.prevent="emit('step', -1)"
      @keydown.esc.prevent="emit('close')"
    />
    <span v-if="modelValue.trim()" class="text-[11px] text-[#646A73] tabular-nums shrink-0">
      {{ total > 0 ? `${cursor + 1} / ${total}` : '0 条匹配' }}
    </span>
    <div class="flex items-center gap-0.5 shrink-0">
      <button title="上一条" :disabled="total === 0" class="p-1 rounded hover:bg-[#E1EAFF] disabled:opacity-40 text-[#646A73]" @click="emit('step', -1)">
        <ChevronUp class="w-3.5 h-3.5" />
      </button>
      <button title="下一条" :disabled="total === 0" class="p-1 rounded hover:bg-[#E1EAFF] disabled:opacity-40 text-[#646A73]" @click="emit('step', 1)">
        <ChevronDown class="w-3.5 h-3.5" />
      </button>
      <button title="关闭搜索" class="p-1 rounded hover:bg-[#EBEDF0] text-[#8F959E]" @click="emit('close')">
        <X class="w-3.5 h-3.5" />
      </button>
    </div>
  </div>
</template>
