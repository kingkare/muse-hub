<script setup lang="ts">
import { MessageSquare, Bot, Sparkles, ShieldCheck, ListTodo, BookOpen, VolumeX, Volume2, Settings, LogOut, Search } from 'lucide-vue-next'

export type NavSection = 'chat' | 'agents' | 'roles' | 'approvals'

defineProps<{
  username: string
  activeNav: NavSection
  totalUnread: number
  pendingCount: number
  agentCount: number
  isMuted: boolean
  wsConnected: boolean
  activeRightTab: 'tasks' | 'ctx' | 'files'
  drawerOpen: boolean
}>()

defineEmits<{
  (e: 'selectNav', section: NavSection): void
  (e: 'openTasks'): void
  (e: 'openContext'): void
  (e: 'toggleMute'): void
  (e: 'openSettings'): void
  (e: 'openCommandPalette'): void
  (e: 'logout'): void
}>()
</script>

<template>
  <aside class="hidden md:flex w-[62px] shrink-0 bg-[#1B2336] text-[#A6B0C3] flex-col items-center justify-between py-3.5 select-none">
    <div class="flex flex-col items-center gap-4 w-full">
      <div class="relative cursor-pointer" :title="`${username} (Owner)`">
        <div class="w-9 h-9 rounded-full bg-gradient-to-br from-[#3370FF] to-[#5B8EFF] text-white font-semibold text-sm flex items-center justify-center shadow">
          {{ username.slice(0, 1).toUpperCase() }}
        </div>
        <span class="absolute bottom-0 right-0 w-2.5 h-2.5 rounded-full ring-2 ring-[#1B2336]" :class="wsConnected ? 'bg-[#34C724]' : 'bg-[#FF8800]'" />
      </div>

      <button class="w-9 h-9 rounded-lg hover:bg-white/10 hover:text-white flex items-center justify-center transition" title="全局命令面板 (Ctrl/⌘ K)" @click="$emit('openCommandPalette')">
        <Search class="w-4 h-4" />
      </button>

      <nav class="flex flex-col items-center gap-1.5 w-full px-1.5 mt-1">
        <button
          class="w-full py-2 rounded-lg flex flex-col items-center gap-0.5 relative transition whitespace-nowrap"
          :class="activeNav === 'chat' ? 'bg-[#3370FF] text-white shadow-sm' : 'hover:bg-white/10 hover:text-white'"
          title="消息工作台"
          @click="$emit('selectNav', 'chat')"
        >
          <MessageSquare class="w-[18px] h-[18px]" />
          <span class="text-[10px]">消息</span>
          <span v-if="totalUnread > 0" class="absolute top-1 right-1 min-w-[16px] h-4 px-1 rounded-full bg-[#F54A45] text-white text-[10px] leading-4 text-center font-medium">
            {{ totalUnread > 99 ? '99+' : totalUnread }}
          </span>
        </button>

        <button
          class="w-full py-2 rounded-lg flex flex-col items-center gap-0.5 relative transition whitespace-nowrap"
          :class="activeNav === 'agents' ? 'bg-[#3370FF] text-white shadow-sm' : 'hover:bg-white/10 hover:text-white'"
          title="我的 Muse 军团（接入与备注管理）"
          @click="$emit('selectNav', 'agents')"
        >
          <Bot class="w-[18px] h-[18px]" />
          <span class="text-[10px]">军团</span>
          <span v-if="agentCount > 0" class="absolute top-1 right-1 px-1 rounded-full bg-white/15 text-[9px] leading-3.5 text-white/90">{{ agentCount }}</span>
        </button>

        <button
          class="w-full py-2 rounded-lg flex flex-col items-center gap-0.5 transition whitespace-nowrap"
          :class="activeNav === 'roles' ? 'bg-[#3370FF] text-white shadow-sm' : 'hover:bg-white/10 hover:text-white'"
          title="角色卡模板库（一键赋予人设）"
          @click="$emit('selectNav', 'roles')"
        >
          <Sparkles class="w-[18px] h-[18px]" />
          <span class="text-[10px]">角色库</span>
        </button>

        <button
          class="w-full py-2 rounded-lg flex flex-col items-center gap-0.5 relative transition whitespace-nowrap"
          :class="activeNav === 'approvals' ? 'bg-[#3370FF] text-white shadow-sm' : 'hover:bg-white/10 hover:text-white'"
          title="全局审批中心"
          @click="$emit('selectNav', 'approvals')"
        >
          <ShieldCheck class="w-[18px] h-[18px]" />
          <span class="text-[10px]">审批</span>
          <span v-if="pendingCount > 0" class="absolute top-1 right-1 min-w-[16px] h-4 px-1 rounded-full bg-[#FF8800] text-white text-[10px] leading-4 text-center font-medium">
            {{ pendingCount }}
          </span>
        </button>

        <div class="w-7 border-t border-white/10 my-1" />

        <button
          class="w-full py-1.5 rounded-lg hover:bg-white/10 hover:text-white flex flex-col items-center gap-0.5 transition whitespace-nowrap"
          :class="activeNav === 'chat' && drawerOpen && activeRightTab === 'tasks' ? 'bg-white/10 text-white' : ''"
          title="展开右侧任务看板"
          @click="$emit('selectNav', 'chat'); $emit('openTasks')"
        >
          <ListTodo class="w-[16px] h-[16px]" />
          <span class="text-[10px]">看板</span>
        </button>

        <button
          class="w-full py-1.5 rounded-lg hover:bg-white/10 hover:text-white flex flex-col items-center gap-0.5 transition whitespace-nowrap"
          :class="activeNav === 'chat' && drawerOpen && activeRightTab === 'ctx' ? 'bg-white/10 text-white' : ''"
          title="展开频道三层上下文"
          @click="$emit('selectNav', 'chat'); $emit('openContext')"
        >
          <BookOpen class="w-[16px] h-[16px]" />
          <span class="text-[10px]">记忆</span>
        </button>
      </nav>
    </div>

    <div class="flex flex-col items-center gap-2">
      <button
        class="w-9 h-9 rounded-lg hover:bg-white/10 flex items-center justify-center transition"
        :class="isMuted ? 'text-[#F54A45] bg-[#F54A45]/15' : 'hover:text-white'"
        :title="isMuted ? '恢复当前频道发言' : '当前频道全体静音'"
        @click="$emit('toggleMute')"
      >
        <VolumeX v-if="isMuted" class="w-4 h-4" /><Volume2 v-else class="w-4 h-4" />
      </button>
      <button class="w-9 h-9 rounded-lg hover:bg-white/10 hover:text-white flex items-center justify-center transition" title="系统设置与手机告警 Webhook" @click="$emit('openSettings')">
        <Settings class="w-4 h-4" />
      </button>
      <button class="w-9 h-9 rounded-lg hover:bg-white/10 hover:text-white flex items-center justify-center transition" title="退出登录" @click="$emit('logout')">
        <LogOut class="w-4 h-4" />
      </button>
    </div>
  </aside>
</template>
