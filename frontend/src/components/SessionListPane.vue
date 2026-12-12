<script setup lang="ts">
import { computed, ref } from 'vue'
import { Search, Plus, Users, KeyRound, Settings2, Bot } from 'lucide-vue-next'
import type { AgentOut, ChannelOut } from '@/types/muse'

const props = defineProps<{
  channels: ChannelOut[]
  agents: AgentOut[]
  activeChannelId: number | null
  unreadByChannel: Record<number, number>
  lastPreviewByChannel: Record<number, string>
  onlineCount: number
}>()

const emit = defineEmits<{
  (e: 'selectChannel', id: number): void
  (e: 'openDm', agentId: number): void
  (e: 'openCreateChannel'): void
  (e: 'openAddAgent'): void
  (e: 'editCredentials', agent: AgentOut): void
}>()

const search = ref('')
const filterTab = ref<'all' | 'group' | 'dm'>('all')
const showPlusMenu = ref(false)

const dmChannelByAgent = computed(() => {
  const map = new Map<number, ChannelOut>()
  for (const ch of props.channels) {
    if (ch.channel_type === 'dm' && ch.dm_agent_id) map.set(ch.dm_agent_id, ch)
  }
  return map
})

const groupChannels = computed(() => {
  const q = search.value.trim().toLowerCase()
  return props.channels.filter(
    (c) =>
      c.channel_type === 'group' &&
      (!q || c.name.toLowerCase().includes(q) || c.slug.toLowerCase().includes(q)),
  )
})

const filteredAgents = computed(() => {
  const q = search.value.trim().toLowerCase()
  return props.agents.filter(
    (a) =>
      !q ||
      a.handle.toLowerCase().includes(q) ||
      a.display_name.toLowerCase().includes(q) ||
      a.role.toLowerCase().includes(q),
  )
})

function statusDotClass(status: AgentOut['status']): string {
  if (status === 'working' || status === 'thinking' || status === 'discussing') return 'bg-[#3370FF] breathe'
  if (status === 'waiting_human') return 'bg-[#FF8800] breathe'
  if (status === 'auth_expired') return 'bg-[#F54A45] breathe'
  if (status === 'idle') return 'bg-[#34C724]'
  return 'bg-[#BBBFBC]'
}

function transportLabel(a: AgentOut): string {
  if (a.status === 'auth_expired') return 'Cookie失效'
  if (a.status === 'pending_handshake') return '待交手'
  if (a.transport === 'muse_direct') return a.approval_policy === 'yolo' ? '直连·YOLO' : '直连Muse'
  if (a.transport === 'hosted') return 'wb2api'
  return '外部Muse'
}

function agentPreview(a: AgentOut): string {
  if (a.status === 'auth_expired') return 'Cookie 已失效，点右侧钥匙热更新'
  if (a.status === 'pending_handshake') return '等待调用 /handshake 交手报到'
  if (a.current_step) return a.progress > 0 && a.status === 'working' ? `[${a.progress}%] ${a.current_step}` : a.current_step
  const dm = dmChannelByAgent.value.get(a.id)
  if (dm && props.lastPreviewByChannel[dm.id]) return props.lastPreviewByChannel[dm.id]
  return a.status === 'idle' ? '空闲在线 · 点击开启 1v1 单聊' : a.status
}

function avatarColor(seed: number): string {
  const palette = ['bg-[#3370FF]', 'bg-[#00B96B]', 'bg-[#FF8800]', 'bg-[#7B61FF]', 'bg-[#00A3BF]']
  return palette[seed % palette.length]
}
</script>

<template>
  <section class="w-[82vw] max-w-[300px] md:w-[276px] shrink-0 bg-white border-r border-[#DEE0E3] flex flex-col select-none h-full">
    <div class="h-[56px] px-3 flex items-center gap-2 shrink-0">
      <div class="flex-1 h-8 px-2.5 rounded-md bg-[#F2F3F5] flex items-center gap-2 text-[#8F959E] focus-within:bg-white focus-within:ring-1 focus-within:ring-[#3370FF]">
        <Search class="w-3.5 h-3.5 shrink-0" />
        <input
          v-model="search"
          type="text"
          placeholder="搜索群聊、Muse 成员"
          class="bg-transparent w-full text-xs text-[#1F2329] focus:outline-none"
        />
      </div>
      <div class="relative shrink-0">
        <button
          title="新建群聊或接入 Muse"
          class="w-8 h-8 rounded-md bg-[#F2F3F5] hover:bg-[#E1EAFF] hover:text-[#3370FF] text-[#646A73] flex items-center justify-center transition"
          @click="showPlusMenu = !showPlusMenu"
        >
          <Plus class="w-4 h-4" />
        </button>
        <div v-if="showPlusMenu" class="absolute right-0 top-10 w-44 rounded-xl bg-white border border-[#DEE0E3] shadow-xl py-1.5 z-30 text-xs">
          <button class="w-full px-3 py-2 hover:bg-[#F2F3F5] flex items-center gap-2 text-left text-[#1F2329]" @click="showPlusMenu = false; emit('openCreateChannel')">
            <Users class="w-3.5 h-3.5 text-[#3370FF]" />新建群聊
          </button>
          <button class="w-full px-3 py-2 hover:bg-[#F2F3F5] flex items-center gap-2 text-left text-[#1F2329]" @click="showPlusMenu = false; emit('openAddAgent')">
            <Bot class="w-3.5 h-3.5 text-[#00B96B]" />接入新 Muse
          </button>
        </div>
      </div>
    </div>

    <div class="px-3 flex items-center gap-3.5 border-b border-[#EBEDF0] text-xs text-[#646A73] shrink-0 whitespace-nowrap">
      <button class="py-2 shrink-0" :class="filterTab === 'all' ? 'tab-active' : 'hover:text-[#1F2329]'" @click="filterTab = 'all'">
        全部
      </button>
      <button class="py-2 shrink-0" :class="filterTab === 'group' ? 'tab-active' : 'hover:text-[#1F2329]'" @click="filterTab = 'group'">
        群聊
      </button>
      <button class="py-2 shrink-0" :class="filterTab === 'dm' ? 'tab-active' : 'hover:text-[#1F2329]'" @click="filterTab = 'dm'">
        单聊
      </button>
      <span class="ml-auto text-[11px] text-[#8F959E] shrink-0">
        在线 <b class="text-[#34C724]">{{ onlineCount }}</b>/{{ agents.length }}
      </span>
    </div>

    <div class="flex-1 overflow-y-auto feishu-scroll p-1.5 space-y-0.5">
      <template v-if="filterTab === 'all' || filterTab === 'group'">
        <button
          v-for="ch in groupChannels"
          :key="`g-${ch.id}`"
          class="w-full text-left px-2.5 py-2.5 rounded-lg flex items-center gap-2.5 transition"
          :class="activeChannelId === ch.id ? 'bg-[#EBF2FF]' : 'hover:bg-[#F5F6F7]'"
          @click="emit('selectChannel', ch.id)"
        >
          <div class="w-10 h-10 rounded-lg text-white text-xs font-semibold flex items-center justify-center shrink-0" :class="avatarColor(ch.id)">
            {{ ch.name.replace(/^#/, '').slice(0, 1).toUpperCase() }}
          </div>
          <div class="min-w-0 flex-1">
            <div class="flex items-center justify-between gap-1 whitespace-nowrap">
              <div class="flex items-center gap-1 min-w-0">
                <span class="text-[13px] font-medium text-[#1F2329] truncate">{{ ch.name }}</span>
                <span class="px-1 rounded text-[10px] bg-[#EBF2FF] text-[#3370FF] shrink-0">群 {{ ch.members.length }}</span>
              </div>
              <span v-if="ch.is_muted" class="text-[10px] text-[#F54A45] shrink-0">静音</span>
            </div>
            <div class="flex items-center justify-between gap-1 mt-0.5">
              <span class="text-xs text-[#8F959E] truncate">{{ lastPreviewByChannel[ch.id] || ch.topic || '暂无消息' }}</span>
              <span
                v-if="(unreadByChannel[ch.id] || 0) > 0"
                class="min-w-[16px] h-4 px-1 rounded-full bg-[#F54A45] text-white text-[10px] leading-4 text-center shrink-0"
              >
                {{ unreadByChannel[ch.id] }}
              </span>
            </div>
          </div>
        </button>
      </template>

      <template v-if="filterTab === 'all' || filterTab === 'dm'">
        <div
          v-for="a in filteredAgents"
          :key="`a-${a.id}`"
          class="w-full text-left px-2.5 py-2.5 rounded-lg flex items-center gap-2.5 transition cursor-pointer group"
          :class="dmChannelByAgent.get(a.id)?.id === activeChannelId ? 'bg-[#EBF2FF]' : 'hover:bg-[#F5F6F7]'"
          @click="emit('openDm', a.id)"
        >
          <div class="relative shrink-0">
            <div
              class="w-10 h-10 rounded-full text-white text-xs font-semibold flex items-center justify-center"
              :class="a.status === 'pending_handshake' ? 'bg-[#8F959E]' : avatarColor(a.id + 2)"
            >
              {{ a.handle.slice(0, 2).toUpperCase() }}
            </div>
            <span class="absolute -bottom-0.5 -right-0.5 w-2.5 h-2.5 rounded-full ring-2 ring-white" :class="statusDotClass(a.status)" />
          </div>
          <div class="min-w-0 flex-1">
            <div class="flex items-center justify-between gap-1 whitespace-nowrap">
              <div class="flex items-center gap-1 min-w-0">
                <span class="text-[13px] font-medium text-[#1F2329] truncate">{{ a.display_name }}</span>
                <span
                  class="px-1 rounded text-[10px] shrink-0"
                  :class="a.status === 'auth_expired' ? 'bg-[#FEECEB] text-[#F54A45]' : 'bg-[#F2F3F5] text-[#646A73]'"
                >
                  {{ transportLabel(a) }}
                </span>
              </div>
              <button
                :title="a.status === 'auth_expired' ? 'Cookie 已失效，点此云端重登' : '配置人设提示词 / 云端登录 / 策略'"
                class="p-1 rounded hover:bg-[#E1EAFF] shrink-0"
                :class="a.status === 'auth_expired' ? 'text-[#F54A45]' : 'text-[#8F959E] hover:text-[#3370FF]'"
                @click.stop="emit('editCredentials', a)"
              >
                <KeyRound v-if="a.status === 'auth_expired'" class="w-3.5 h-3.5" />
                <Settings2 v-else class="w-3.5 h-3.5" />
              </button>
            </div>
            <div class="flex items-center justify-between gap-1 mt-0.5">
              <span class="text-xs text-[#8F959E] truncate">{{ agentPreview(a) }}</span>
              <span
                v-if="dmChannelByAgent.get(a.id) && (unreadByChannel[dmChannelByAgent.get(a.id)!.id] || 0) > 0"
                class="min-w-[16px] h-4 px-1 rounded-full bg-[#F54A45] text-white text-[10px] leading-4 text-center shrink-0"
              >
                {{ unreadByChannel[dmChannelByAgent.get(a.id)!.id] }}
              </span>
            </div>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>
