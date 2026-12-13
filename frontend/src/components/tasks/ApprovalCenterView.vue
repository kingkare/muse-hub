<script setup lang="ts">
import { computed, ref } from 'vue'
import { ShieldCheck, ArrowUpRight } from 'lucide-vue-next'
import FeishuCard from '@/components/shared/FeishuCard.vue'
import type { ChannelOut, InteractionOut } from '@/types/muse'

const props = defineProps<{ interactions: InteractionOut[]; channels: ChannelOut[] }>()
const emit = defineEmits<{
  (e: 'respond', payload: { id: number; action: 'approve' | 'reject' | 'continue' | 'decide'; choice_id?: string; note?: string; pin?: string }): void
  (e: 'jumpChannel', channelId: number): void
}>()

const filter = ref<'pending' | 'all'>('pending')
const filtered = computed(() =>
  filter.value === 'pending' ? props.interactions.filter((i) => i.status === 'pending') : props.interactions,
)

function channelName(id: number): string {
  return props.channels.find((c) => c.id === id)?.name || `频道 #${id}`
}
</script>

<template>
  <main class="flex-1 min-w-0 flex flex-col bg-[#F7F8FA] overflow-hidden">
    <header class="min-h-[56px] py-2.5 px-3.5 sm:px-6 bg-white border-b border-[#DEE0E3] flex items-center justify-between gap-2.5 flex-wrap shrink-0">
      <div class="min-w-0">
        <h1 class="text-[15px] sm:text-base font-semibold text-[#1F2329] flex items-center gap-1.5">
          <ShieldCheck class="w-4 h-4 text-[#FF8800] shrink-0" />全局审批中心
        </h1>
        <p class="text-[11px] sm:text-xs text-[#8F959E] hidden sm:block">集中处理所有群聊与单聊里的 Meta Sentinel 原生审批与高危放行请求</p>
      </div>
      <div class="flex items-center gap-1 p-1 rounded-lg bg-[#F2F3F5] text-xs shrink-0">
        <button class="px-3 py-1 rounded-md transition" :class="filter === 'pending' ? 'bg-white text-[#1F2329] font-medium shadow-sm' : 'text-[#646A73]'" @click="filter = 'pending'">待处理</button>
        <button class="px-3 py-1 rounded-md transition" :class="filter === 'all' ? 'bg-white text-[#1F2329] font-medium shadow-sm' : 'text-[#646A73]'" @click="filter = 'all'">全部记录 ({{ interactions.length }})</button>
      </div>
    </header>

    <div class="flex-1 overflow-y-auto feishu-scroll p-3.5 sm:p-6">
      <div v-if="filtered.length === 0" class="max-w-md mx-auto mt-16 p-8 rounded-2xl bg-white border border-[#E6E9F0] text-center space-y-2">
        <p class="text-sm font-semibold text-[#1F2329]">{{ filter === 'pending' ? '当前没有待处理审批' : '暂无历史审批记录' }}</p>
        <p class="text-xs text-[#8F959E]">当开启「手动审批」的 Muse 触发敏感操作时，审批卡会自动汇集到这里并弹出桌面通知</p>
      </div>

      <div v-else class="grid grid-cols-1 lg:grid-cols-2 gap-4 max-w-5xl">
        <div v-for="item in filtered" :key="item.id" class="space-y-1.5">
          <div class="flex items-center justify-between px-1 text-xs text-[#8F959E]">
            <span>来自 {{ channelName(item.channel_id) }}</span>
            <button class="inline-flex items-center gap-0.5 text-[#3370FF] hover:underline" @click="emit('jumpChannel', item.channel_id)">
              回原群查看<ArrowUpRight class="w-3.5 h-3.5" />
            </button>
          </div>
          <FeishuCard :interaction="item" @respond="emit('respond', $event)" />
        </div>
      </div>
    </div>
  </main>
</template>
