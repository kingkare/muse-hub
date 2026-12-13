<script setup lang="ts">
import { computed } from 'vue'
import type { TaskEventOut } from '@/types/muse'

const props = defineProps<{ events: TaskEventOut[] }>()
const visibleEvents = computed(() => [...props.events].reverse().slice(0, 8))

const labels: Record<string, string> = {
  created: '创建任务',
  assigned: '变更执行者',
  claimed: '领取任务',
  status_changed: '状态变更',
}

function describe(event: TaskEventOut) {
  if (event.event_type !== 'status_changed') return event.actor
  const from = Array.isArray(event.detail.from) ? event.detail.from.join(', ') : String(event.detail.from ?? '')
  return `${event.actor} · ${from} → ${String(event.detail.to ?? '')}`
}

function formatTime(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}
</script>

<template>
  <div v-if="events.length" class="space-y-1.5">
    <p class="text-[11px] font-semibold text-[#1F2329]">任务时间线</p>
    <div v-for="event in visibleEvents" :key="event.id" class="flex items-start gap-2 text-[10px] text-[#8F959E]">
      <span class="mt-1 w-1.5 h-1.5 rounded-full bg-[#9DBBFF] shrink-0" />
      <span class="text-[#4E5969] shrink-0">{{ labels[event.event_type] || event.event_type }}</span>
      <span class="truncate flex-1">{{ describe(event) }}</span>
      <span class="shrink-0">{{ formatTime(event.created_at) }}</span>
    </div>
  </div>
</template>
