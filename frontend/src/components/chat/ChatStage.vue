<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { UserPlus, VolumeX, Volume2, PanelRight, Menu, Eraser, Trash2, X, Search, Monitor, Download } from 'lucide-vue-next'
import { channelApi } from '@/api/endpoints'
import FeishuCard from '@/components/shared/FeishuCard.vue'
import MessageBubble from '@/components/chat/MessageBubble.vue'
import ChatComposer from '@/components/chat/ChatComposer.vue'
import ChatSearchBar from '@/components/chat/ChatSearchBar.vue'
import ChatScrollControls from '@/components/chat/ChatScrollControls.vue'
import YoloNoticePill from '@/components/shared/YoloNoticePill.vue'
import OnboardingGuideCard from '@/components/chat/OnboardingGuideCard.vue'
import LiveProgressBar from '@/components/chat/LiveProgressBar.vue'
import { formatChatTime, formatDateDivider, localDayKey } from '@/utils/chatTime'
import type { AgentOut, ChannelOut, InteractionOut, MessageOut, TaskOut } from '@/types/muse'

const props = defineProps<{
  channel: ChannelOut | null
  messages: MessageOut[]
  agents: AgentOut[]
  tasks: TaskOut[]
  interactions: InteractionOut[]
  ownerName: string
  hasMoreMessages?: boolean
  loadingOlder?: boolean
}>()

const emit = defineEmits<{
  (e: 'send', payload: { content: string; mode: 'chat' | 'discuss'; attachmentIds: string[] }): void
  (e: 'loadOlder'): void
  (e: 'toggleMute'): void
  (e: 'toggleDrawer'): void
  (e: 'toggleMobileNav'): void
  (e: 'openAddMember'): void
  (e: 'openAddAgent'): void
  (e: 'goRoles'): void
  (e: 'openVmScreen'): void
  (e: 'openCreateTask'): void
  (e: 'openSecret'): void
  (e: 'stopGenerating', agentId?: number): void
  (e: 'clearChannel'): void
  (e: 'deleteChannel'): void
  (e: 'chooseOption', payload: { messageId: number; option: string; widgetId?: string | null }): void
  (e: 'pinMessage', msg: MessageOut): void
  (e: 'deleteMessage', messageId: number): void
  (e: 'retryMessage', payload: { messageId: number; agentId?: number }): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
  (e: 'respondInteraction', payload: { id: number; action: 'approve' | 'reject' | 'continue' | 'decide'; choice_id?: string; note?: string; pin?: string }): void
}>()

const feedRef = ref<HTMLElement | null>(null)
const composerRef = ref<InstanceType<typeof ChatComposer> | null>(null)
const lightboxUrl = ref<string | null>(null)
const isNearBottom = ref(true)
const showScrollTop = ref(false)
const unreadBelow = ref(0)
const searchOpen = ref(false)
const searchQuery = ref('')
const matchCursor = ref(0)
const highlightedMsgId = ref<number | null>(null)

const interactionByMessageId = computed(() => new Map(props.interactions.map((i) => [i.message_id, i])))
const taskById = computed(() => new Map(props.tasks.map((t) => [t.id, t])))
const agentById = computed(() => new Map(props.agents.map((a) => [a.id, a])))

const channelMembers = computed(() => {
  if (!props.channel) return []
  const ids = new Set(props.channel.members.map((m) => m.agent_id))
  return props.agents.filter((a) => ids.has(a.id))
})
const thinkingMembers = computed(() => channelMembers.value.filter((a) => a.status === 'working' || a.status === 'thinking'))

const searchMatches = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return []
  return props.messages.filter((m) => m.content.toLowerCase().includes(q) || m.sender_name.toLowerCase().includes(q))
})

function onFeedScroll() {
  const el = feedRef.value
  if (!el) return
  const distBottom = el.scrollHeight - el.scrollTop - el.clientHeight
  isNearBottom.value = distBottom < 120
  showScrollTop.value = el.scrollTop > 360
  if (isNearBottom.value) unreadBelow.value = 0
}

function scrollToBottom(smooth = true) {
  if (!feedRef.value) return
  feedRef.value.scrollTo({ top: feedRef.value.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  unreadBelow.value = 0
  isNearBottom.value = true
}

function scrollToTop() { feedRef.value?.scrollTo({ top: 0, behavior: 'smooth' }) }
function jumpToMessage(msgId: number) {
  highlightedMsgId.value = msgId
  nextTick(() => feedRef.value?.querySelector(`[data-msg-id="${msgId}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  window.setTimeout(() => { if (highlightedMsgId.value === msgId) highlightedMsgId.value = null }, 2400)
}

function stepSearch(delta: number) {
  const list = searchMatches.value
  if (!list.length) return
  matchCursor.value = (matchCursor.value + delta + list.length) % list.length
  jumpToMessage(list[matchCursor.value].id)
}

watch(searchQuery, () => {
  matchCursor.value = Math.max(0, searchMatches.value.length - 1)
  if (searchMatches.value.length) jumpToMessage(searchMatches.value[matchCursor.value].id)
})

watch(() => props.channel?.id, async () => {
  searchOpen.value = false
  searchQuery.value = ''
  unreadBelow.value = 0
  isNearBottom.value = true
  await nextTick()
  scrollToBottom(false)
})

watch(
  () => [props.messages.length, props.messages[props.messages.length - 1]?.id ?? 0] as const,
  async ([len, lastId], [prevLen, prevLastId]) => {
    await nextTick()
    if (prevLen > 0 && lastId === prevLastId) return
    const last = props.messages[len - 1]
    if (prevLen === 0 || isNearBottom.value || last?.sender_type === 'human') scrollToBottom(prevLen > 0)
    else if (len > prevLen) unreadBelow.value += len - prevLen
  },
)

defineExpose({ jumpToMessage, openLightbox: (url: string) => { lightboxUrl.value = url } })

function transportTag(agentId: number | null): string {
  const t = agentId ? agentById.value.get(agentId)?.transport : undefined
  return t === 'muse_direct' ? 'Meta直连' : t === 'hosted' ? '站内托管' : t ? '外部交手' : ''
}
function agentDisplayLabel(msg: MessageOut): string {
  if (msg.sender_type === 'human') return props.ownerName
  const ag = msg.sender_id ? agentById.value.get(msg.sender_id) : undefined
  return ag && ag.display_name && ag.display_name !== ag.handle ? `${ag.display_name} (@${ag.handle})` : msg.sender_name
}
function showDateDivider(idx: number): boolean {
  return idx === 0 || localDayKey(props.messages[idx].created_at) !== localDayKey(props.messages[idx - 1].created_at)
}
function onQuote(msg: MessageOut) {
  composerRef.value?.setQuote(msg.sender_type === 'human' ? props.ownerName : `@${msg.sender_name}`, msg.content)
}
</script>

<template>
  <main class="flex-1 min-w-0 flex flex-col bg-white">
    <header class="h-[54px] sm:h-[56px] px-2.5 sm:px-5 border-b border-[#DEE0E3] flex items-center justify-between gap-1.5 sm:gap-2 shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <button title="切换群聊/成员列表" class="md:hidden w-8 h-8 rounded-md hover:bg-[#F2F3F5] text-[#4E5969] flex items-center justify-center shrink-0" @click="emit('toggleMobileNav')">
          <Menu class="w-4 h-4" />
        </button>
        <template v-if="channel">
          <div
            class="w-8 h-8 text-white text-xs font-semibold flex items-center justify-center shrink-0"
            :class="channel.channel_type === 'group' ? 'rounded-lg bg-[#3370FF]' : 'rounded-full bg-[#3370FF]'"
          >
            {{ channel.name.replace(/^[@#]/, '').slice(0, 2).toUpperCase() }}
          </div>
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 whitespace-nowrap">
              <h1 class="text-[15px] font-semibold text-[#1F2329] truncate">{{ channel.name }}</h1>
              <span class="px-1.5 py-0.5 rounded text-[11px] bg-[#EBF2FF] text-[#3370FF] font-medium shrink-0">
                {{ channel.channel_type === 'group' ? `群聊 · ${channel.members.length}` : '1v1 单聊' }}
              </span>
              <span v-if="channel.is_muted" class="px-1.5 py-0.5 rounded text-[11px] bg-[#FEECEB] text-[#F54A45] font-medium shrink-0">
                已静音
              </span>
            </div>
            <p class="text-[12px] text-[#8F959E] truncate flex items-center gap-1.5">
              <button v-if="channel.channel_type === 'group'" type="button" title="点击修改本群最大接力次数" class="px-1.5 py-0.2 rounded bg-[#FFF7E6] hover:bg-[#FFE7BA] text-[#D46B08] text-[11px] font-medium shrink-0 transition" @click="emit('openAddMember')">接力上限 {{ channel.max_hops }} 次</button>
              <span class="truncate">{{ channel.channel_type === 'group' ? (channel.topic || '多智能体协作群，管理员指令优先') : '无需 @，独立会话隔离 · 直达目标智能体' }}</span>
            </p>
          </div>
        </template>
      </div>

      <div class="flex items-center gap-0.5 text-[#646A73] shrink-0 whitespace-nowrap">
        <button v-if="channelMembers.some((a) => a.transport === 'muse_direct')" title="查看并接管 Muse 虚拟机实时屏幕" class="h-8 px-2 rounded-md hover:bg-[#EBF2FF] text-[#3370FF] text-xs font-medium flex items-center gap-1 transition" @click="emit('openVmScreen')">
          <Monitor class="w-4 h-4 shrink-0" /><span class="hidden xl:inline">看 VM</span>
        </button>
        <button v-if="channel" title="搜索本频道消息" class="w-8 h-8 rounded-md hover:bg-[#F2F3F5] flex items-center justify-center transition" :class="searchOpen ? 'bg-[#EBF2FF] text-[#3370FF]' : ''" @click="searchOpen = !searchOpen; if (!searchOpen) searchQuery = ''">
          <Search class="w-4 h-4" />
        </button>
        <button v-if="channel?.channel_type === 'group'" title="编辑群备注 / 邀请成员 / 自动接话开关" class="h-8 px-2 rounded-md hover:bg-[#F2F3F5] text-xs flex items-center gap-1 transition" @click="emit('openAddMember')">
          <UserPlus class="w-4 h-4 shrink-0" /><span class="hidden xl:inline">群设置 / 邀请</span>
        </button>
        <button :title="channel?.is_muted ? '恢复发言' : '本群静音'" class="h-8 px-2 rounded-md hover:bg-[#F2F3F5] text-xs flex items-center gap-1 transition" :class="channel?.is_muted ? 'text-[#F54A45]' : ''" @click="emit('toggleMute')">
          <VolumeX v-if="channel?.is_muted" class="w-4 h-4 shrink-0" /><Volume2 v-else class="w-4 h-4 shrink-0" />
          <span class="hidden xl:inline">{{ channel?.is_muted ? '恢复' : '静音' }}</span>
        </button>
        <a v-if="channel" :href="channelApi.exportUrl(channel.id)" download title="导出聊天记录 (Markdown)" class="w-8 h-8 rounded-md hover:bg-[#F2F3F5] hover:text-[#1F2329] flex items-center justify-center transition"><Download class="w-4 h-4" /></a>
        <button v-if="channel" title="清空本频道聊天记录" class="hidden sm:flex w-8 h-8 rounded-md hover:bg-[#F2F3F5] hover:text-[#1F2329] items-center justify-center transition" @click="emit('clearChannel')"><Eraser class="w-4 h-4" /></button>
        <button v-if="channel?.channel_type === 'group' && channel.slug !== 'general'" title="删除该自定义群聊" class="hidden sm:flex w-8 h-8 rounded-md hover:bg-[#FEECEB] hover:text-[#F54A45] items-center justify-center transition" @click="emit('deleteChannel')"><Trash2 class="w-4 h-4" /></button>
        <button title="展开/收起右侧任务与上下文" class="w-8 h-8 rounded-md hover:bg-[#F2F3F5] flex items-center justify-center transition" @click="emit('toggleDrawer')"><PanelRight class="w-4 h-4" /></button>
      </div>
    </header>

    <ChatSearchBar v-if="searchOpen" v-model="searchQuery" :total="searchMatches.length" :cursor="matchCursor" @step="stepSearch" @close="searchOpen = false; searchQuery = ''" />

    <div class="relative flex-1 min-h-0 flex flex-col">
      <div ref="feedRef" class="flex-1 overflow-y-auto feishu-scroll px-3 sm:px-6 py-3 sm:py-4 space-y-4 sm:space-y-5 bg-[#FAFAFB]" @scroll="onFeedScroll">
      <div v-if="hasMoreMessages" class="text-center">
        <button :disabled="loadingOlder" class="px-3 py-1 rounded-full bg-white border border-[#DEE0E3] hover:border-[#3370FF] text-xs text-[#3370FF] font-medium shadow-sm disabled:opacity-50" @click="emit('loadOlder')">
          {{ loadingOlder ? '加载更早消息中...' : '↑ 加载更早历史消息' }}
        </button>
      </div>
      <OnboardingGuideCard
        v-if="messages.length === 0"
        :agents="agents"
        @add-agent="emit('openAddAgent')"
        @open-vm="emit('openVmScreen')"
        @go-roles="emit('goRoles')"
      />

      <template v-for="(msg, idx) in messages" :key="msg.id">
        <div v-if="showDateDivider(idx)" class="flex items-center justify-center py-1">
          <span class="px-3 py-0.5 rounded-full bg-[#EBEDF0]/80 text-[11px] text-[#646A73] font-medium">{{ formatDateDivider(msg.created_at) }}</span>
        </div>

        <YoloNoticePill v-if="msg.content.startsWith('🛡️ YOLO 自动放行')" :data-msg-id="msg.id" :content="msg.content" :time="formatChatTime(msg.created_at)" />

        <div v-else-if="msg.sender_type === 'system' && msg.msg_type !== 'secret_receipt'" :data-msg-id="msg.id" class="text-center text-xs text-[#8F959E] py-1 space-y-1 rounded-xl transition" :class="highlightedMsgId === msg.id ? 'ring-2 ring-[#3370FF]/50 bg-[#EBF2FF]/60 p-1.5' : ''">
          <span class="inline-block px-3 py-1 rounded-full bg-[#F2F3F5]">{{ msg.content }}</span>
          <div v-if="msg.meta?.retry_message_id">
            <button class="px-2.5 py-0.5 rounded-full bg-[#EBF2FF] text-[#3370FF] hover:bg-[#D6E4FF] text-[11px] font-medium" @click="emit('retryMessage', { messageId: msg.meta!.retry_message_id!, agentId: msg.meta?.failed_agent_id })">
              重新发送
            </button>
          </div>
        </div>

        <div v-else :data-msg-id="msg.id" class="flex items-start gap-2.5 rounded-xl transition" :class="[msg.sender_type === 'human' ? 'flex-row-reverse' : '', highlightedMsgId === msg.id ? 'ring-2 ring-[#3370FF]/50 bg-[#EBF2FF]/60 p-1.5 -m-1.5' : '']">
          <div class="w-8 h-8 rounded-full text-white text-xs font-semibold flex items-center justify-center shrink-0 shadow-sm" :class="msg.sender_type === 'human' ? 'bg-gradient-to-br from-[#3370FF] to-[#5B8EFF]' : 'bg-[#00B96B]'">
            {{ (msg.sender_type === 'human' ? ownerName : msg.sender_name).slice(0, 2).toUpperCase() }}
          </div>
          <div class="space-y-1 min-w-0 flex-1 flex flex-col" :class="msg.sender_type === 'human' ? 'items-end' : 'items-start'">
            <div class="text-xs text-[#8F959E] flex items-center gap-1.5 whitespace-nowrap" :class="msg.sender_type === 'human' ? 'flex-row-reverse' : ''">
              <b class="text-[#1F2329] font-medium">{{ agentDisplayLabel(msg) }}</b>
              <span v-if="msg.sender_type === 'agent' && transportTag(msg.sender_id)" class="px-1.5 rounded bg-[#EEF2FF] text-[#4338CA] text-[10px] font-medium">
                {{ transportTag(msg.sender_id) }}
              </span>
              <span v-if="msg.meta?.proactive_push" class="px-1.5 rounded bg-[#E8F8E5] text-[#237804] text-[10px] font-medium">主动提醒</span>
              <button v-if="msg.hop_count > 0" type="button" title="点击修改本群最大接力次数" class="px-1.5 rounded bg-[#FFF7E6] hover:bg-[#FFE7BA] text-[#D46B08] text-[10px] font-medium transition" @click="channel?.channel_type === 'group' && emit('openAddMember')">接力 {{ msg.hop_count }}/{{ channel?.max_hops || 6 }}</button>
              <span>{{ formatChatTime(msg.created_at) }}</span>
            </div>

            <FeishuCard v-if="msg.msg_type === 'approval' && interactionByMessageId.get(msg.id)" :interaction="interactionByMessageId.get(msg.id)" @respond="emit('respondInteraction', $event)" />
            <FeishuCard
              v-else-if="msg.msg_type === 'task_card' && msg.task_id && taskById.get(msg.task_id)"
              :task="taskById.get(msg.task_id)"
              :assignee-handle="taskById.get(msg.task_id)?.assignee_agent_id ? agentById.get(taskById.get(msg.task_id)!.assignee_agent_id!)?.handle : undefined"
            />
            <MessageBubble
              v-else
              :msg="msg"
              @quote="onQuote"
              @pin-memory="emit('pinMessage', $event)"
              @delete="emit('deleteMessage', $event)"
              @choose="emit('chooseOption', $event)"
              @preview-image="lightboxUrl = $event"
              @retry="emit('retryMessage', $event)"
            />
          </div>
        </div>
      </template>
      </div>

      <ChatScrollControls :show-top="showScrollTop" :show-bottom="!isNearBottom" :unread-below="unreadBelow" @top="scrollToTop" @bottom="scrollToBottom(true)" />
    </div>

    <LiveProgressBar :channel-id="channel?.id ?? null" :thinking-members="thinkingMembers" @open-vm-screen="emit('openVmScreen')" @stop-generating="emit('stopGenerating', $event)" />

    <ChatComposer
      ref="composerRef"
      :channel="channel"
      :channel-members="channelMembers"
      @send="emit('send', $event)"
      @open-create-task="emit('openCreateTask')"
      @open-secret="emit('openSecret')"
      @stop-generating="emit('stopGenerating')"
      @clear-channel="emit('clearChannel')"
      @toggle-mute="emit('toggleMute')"
      @toast="emit('toast', $event)"
    />

    <!-- 高清图片灯箱 -->
    <div v-if="lightboxUrl" class="fixed inset-0 bg-black/80 z-50 flex items-center justify-center p-6" @click="lightboxUrl = null">
      <button class="absolute top-4 right-4 p-2 rounded-full bg-white/15 hover:bg-white/25 text-white"><X class="w-5 h-5" /></button>
      <img :src="lightboxUrl" class="max-w-[92vw] max-h-[90vh] rounded-lg shadow-2xl object-contain" @click.stop />
    </div>
  </main>
</template>
