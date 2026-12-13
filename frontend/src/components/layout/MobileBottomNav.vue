<script setup lang="ts">
import { MessageSquare, Bot, Sparkles, ShieldCheck, LogOut, Search } from 'lucide-vue-next'
import type { NavSection } from '@/components/layout/AppNavRail.vue'

defineProps<{
  activeNav: NavSection
  totalUnread: number
  pendingCount: number
  agentCount: number
  wsConnected: boolean
}>()

defineEmits<{
  (e: 'selectNav', section: NavSection): void
  (e: 'openCommandPalette'): void
  (e: 'logout'): void
}>()
</script>

<template>
  <nav class="md:hidden shrink-0 bg-white border-t border-[#DEE0E3] safe-bottom select-none z-20">
    <div class="grid grid-cols-6 h-[54px] text-[11px] text-[#646A73]">
      <button
        class="relative flex flex-col items-center justify-center gap-0.5 transition"
        :class="activeNav === 'chat' ? 'text-[#3370FF] font-semibold' : ''"
        @click="$emit('selectNav', 'chat')"
      >
        <div class="relative">
          <MessageSquare class="w-[19px] h-[19px]" />
          <span v-if="totalUnread > 0" class="absolute -top-1.5 -right-2.5 min-w-[16px] h-4 px-1 rounded-full bg-[#F54A45] text-white text-[10px] leading-4 text-center font-medium">
            {{ totalUnread > 99 ? '99+' : totalUnread }}
          </span>
        </div>
        <span>消息</span>
      </button>

      <button
        class="relative flex flex-col items-center justify-center gap-0.5 transition"
        :class="activeNav === 'agents' ? 'text-[#3370FF] font-semibold' : ''"
        @click="$emit('selectNav', 'agents')"
      >
        <div class="relative">
          <Bot class="w-[19px] h-[19px]" />
          <span v-if="agentCount > 0" class="absolute -top-1.5 -right-2.5 min-w-[15px] h-3.5 px-1 rounded-full bg-[#EBF2FF] text-[#3370FF] text-[9px] leading-3.5 text-center font-medium">
            {{ agentCount }}
          </span>
        </div>
        <span>军团</span>
      </button>

      <button
        class="flex flex-col items-center justify-center gap-0.5 transition"
        :class="activeNav === 'roles' ? 'text-[#3370FF] font-semibold' : ''"
        @click="$emit('selectNav', 'roles')"
      >
        <Sparkles class="w-[19px] h-[19px]" />
        <span>角色库</span>
      </button>

      <button
        class="relative flex flex-col items-center justify-center gap-0.5 transition"
        :class="activeNav === 'approvals' ? 'text-[#3370FF] font-semibold' : ''"
        @click="$emit('selectNav', 'approvals')"
      >
        <div class="relative">
          <ShieldCheck class="w-[19px] h-[19px]" />
          <span v-if="pendingCount > 0" class="absolute -top-1.5 -right-2.5 min-w-[16px] h-4 px-1 rounded-full bg-[#FF8800] text-white text-[10px] leading-4 text-center font-medium">
            {{ pendingCount }}
          </span>
        </div>
        <span>审批</span>
      </button>

      <button class="flex flex-col items-center justify-center gap-0.5 transition" @click="$emit('openCommandPalette')">
        <Search class="w-[19px] h-[19px]" />
        <span>搜索</span>
      </button>

      <button class="flex flex-col items-center justify-center gap-0.5 text-[#8F959E] active:text-[#F54A45] transition" @click="$emit('logout')">
        <div class="relative">
          <LogOut class="w-[18px] h-[18px]" />
          <span class="absolute -top-0.5 -right-1 w-2 h-2 rounded-full ring-1 ring-white" :class="wsConnected ? 'bg-[#34C724]' : 'bg-[#FF8800]'" />
        </div>
        <span>退出</span>
      </button>
    </div>
  </nav>
</template>
