<script setup lang="ts">
import type { TaskOut } from '@/types/muse'

defineProps<{ task: TaskOut }>()
</script>

<template>
  <div v-if="task.expected_output || task.acceptance_criteria.length" class="rounded-lg border border-[#EBEDF0] bg-[#FCFCFD] p-2.5 space-y-2">
    <p class="text-[11px] font-semibold text-[#1F2329]">任务契约</p>
    <div v-if="task.expected_output">
      <p class="text-[10px] text-[#8F959E] mb-0.5">期望产出</p>
      <p class="text-[11px] text-[#4E5969] leading-relaxed whitespace-pre-wrap break-words">{{ task.expected_output }}</p>
    </div>
    <div v-if="task.acceptance_criteria.length">
      <p class="text-[10px] text-[#8F959E] mb-1">验收标准</p>
      <ul class="space-y-1">
        <li v-for="(item, index) in task.acceptance_criteria" :key="index" class="flex gap-1.5 text-[11px] text-[#4E5969] leading-snug">
          <span class="mt-1 w-1 h-1 rounded-full bg-[#3370FF] shrink-0" />
          <span class="break-words">{{ item }}</span>
        </li>
      </ul>
    </div>
  </div>
</template>
