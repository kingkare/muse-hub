<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { Monitor, Hand, Bot, RefreshCw, ExternalLink, X, ClipboardPaste, Power, MessageSquare } from 'lucide-vue-next'
import VmSideChatPane from '@/components/vm/VmSideChatPane.vue'
import VmMobileTopBar from '@/components/vm/VmMobileTopBar.vue'
import VmMobileDock from '@/components/vm/VmMobileDock.vue'
import VmMobileChatSheet from '@/components/vm/VmMobileChatSheet.vue'
import VmMobileToolsSheet from '@/components/vm/VmMobileToolsSheet.vue'
import { vmScreenApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, VmScreenStatusOut } from '@/types/muse'

const props = defineProps<{
  agent: AgentOut | null
  directAgents: AgentOut[]
  ownerName: string
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'switchAgent', agent: AgentOut): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

const loading = ref(false)
const busy = ref(false)
const errorMsg = ref('')
const clipText = ref('')
const sendingClip = ref(false)
const iframeKey = ref(0)
const showChatDesktop = ref(true)
const mobileChatOpen = ref(false)
const mobileToolsOpen = ref(false)
const previewUrl = ref<string | null>(null)
const session = ref<VmScreenStatusOut | null>(null)
let pollTimer: number | null = null

const isUserControl = computed(() => session.value?.control_owner === 'user')

function clearPoll() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function connectVm(taskId?: string) {
  if (!props.agent) return
  loading.value = true
  errorMsg.value = ''
  if (!taskId) session.value = null
  try {
    session.value = await vmScreenApi.start(props.agent.id, taskId)
    iframeKey.value += 1
    clearPoll()
    pollTimer = window.setInterval(refreshStatus, 5000)
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '连接 Muse 虚拟机画面失败'
  } finally {
    loading.value = false
  }
}

async function refreshStatus() {
  if (!props.agent || !session.value?.active) return
  try {
    const st = await vmScreenApi.status(props.agent.id)
    if (st.active) session.value = st
  } catch {
    // ignore transient poll errors
  }
}

async function onTakeover() {
  if (!props.agent || busy.value) return
  busy.value = true
  try {
    session.value = await vmScreenApi.takeover(props.agent.id)
    emit('toast', { text: `已接管 @${props.agent.handle} 的 VM 浏览器，可直接点击和输入`, tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '接管失败', tone: 'error' })
  } finally {
    busy.value = false
  }
}

async function onRelease(closeBrowser = false) {
  if (!props.agent || busy.value) return
  busy.value = true
  try {
    session.value = await vmScreenApi.release(props.agent.id, closeBrowser)
    if (closeBrowser) {
      clearPoll()
      emit('toast', { text: `已关闭 @${props.agent.handle} 的 VM 浏览器`, tone: 'info' })
      emit('close')
    } else {
      emit('toast', { text: `已将控制权交还给 @${props.agent.handle}`, tone: 'success' })
    }
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '交还失败', tone: 'error' })
  } finally {
    busy.value = false
  }
}

async function onSendClipboard() {
  if (!props.agent || !clipText.value || sendingClip.value) return
  sendingClip.value = true
  try {
    await vmScreenApi.clipboard(props.agent.id, clipText.value)
    clipText.value = ''
    emit('toast', { text: '已写入 VM 剪贴板，在下方画面按 Ctrl+V 即可粘贴', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '写入剪贴板失败', tone: 'error' })
  } finally {
    sendingClip.value = false
  }
}

function onSelectAgent(ev: Event) {
  const id = Number((ev.target as HTMLSelectElement).value)
  const target = props.directAgents.find((a) => a.id === id)
  if (target) emit('switchAgent', target)
}

watch(
  () => props.agent?.id,
  (id) => {
    clearPoll()
    if (id) connectVm()
    else session.value = null
  },
  { immediate: true },
)

onUnmounted(clearPoll)
</script>

<template>
  <div v-if="agent" class="fixed inset-0 bg-black/65 flex items-center justify-center p-0 sm:p-2.5 z-50">
    <div class="w-full max-w-[1440px] h-[100dvh] sm:h-[92vh] rounded-none sm:rounded-xl bg-white shadow-2xl border-0 sm:border border-[#DEE0E3] flex flex-col overflow-hidden">
      <div class="hidden lg:flex px-4 py-2.5 border-b border-[#EBEDF0] items-center justify-between gap-2 shrink-0 flex-wrap">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#1B2336] text-[#60A5FA] flex items-center justify-center shrink-0">
            <Monitor class="w-4 h-4" />
          </div>
          <div class="min-w-0">
            <div class="flex items-center gap-2 flex-wrap">
              <span class="text-[14px] font-semibold text-[#1F2329]">Muse VM 实时画面</span>
              <select
                v-if="directAgents.length > 1"
                :value="agent.id"
                class="text-xs px-2 py-0.5 rounded border border-[#D0D7E5] bg-[#F8FAFF] text-[#1F2329] font-medium"
                @change="onSelectAgent"
              >
                <option v-for="a in directAgents" :key="a.id" :value="a.id">{{ a.display_name }} (@{{ a.handle }})</option>
              </select>
              <span v-else class="text-xs font-mono text-[#646A73]">@{{ agent.handle }}</span>
              <span
                v-if="session?.active"
                class="px-2 py-0.5 rounded-full text-[11px] font-medium"
                :class="isUserControl ? 'bg-[#E8F8E5] text-[#237804]' : 'bg-[#EBF2FF] text-[#3370FF]'"
              >
                {{ isUserControl ? '人工已接管 · 可鼠键操作' : 'Muse 自主运行中 · 观战' }}
              </span>
            </div>
            <p class="text-[11px] text-[#8F959E] truncate max-w-[520px]">
              {{ session?.current_url || session?.page_title || '直连 Meta VM Noise-XX 加密桌面流（可随时接管或交还给 Muse）' }}
            </p>
          </div>
        </div>

        <div class="flex items-center gap-1.5 shrink-0 text-xs">
          <button
            v-if="session?.active && !isUserControl"
            :disabled="busy"
            class="px-3 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] text-white font-medium inline-flex items-center gap-1"
            @click="onTakeover"
          >
            <Hand class="w-3.5 h-3.5" />接管控制
          </button>
          <button
            v-if="session?.active && isUserControl"
            :disabled="busy"
            class="px-3 py-1.5 rounded-md bg-[#00B96B] hover:bg-[#009A58] text-white font-medium inline-flex items-center gap-1"
            @click="onRelease(false)"
          >
            <Bot class="w-3.5 h-3.5" />交还给 Muse
          </button>
          <button title="展开/收起右侧 1v1 实时对话栏" class="hidden lg:inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border transition" :class="showChatDesktop ? 'bg-[#EBF2FF] border-[#BFD5FF] text-[#3370FF] font-medium' : 'border-[#DEE0E3] text-[#4E5969] hover:bg-[#F5F6F7]'" @click="showChatDesktop = !showChatDesktop">
            <MessageSquare class="w-3.5 h-3.5" />{{ showChatDesktop ? '隐藏对话' : '实时对话' }}
          </button>
          <button title="重连画面" class="px-2 py-1.5 rounded-md border border-[#DEE0E3] hover:bg-[#F5F6F7] text-[#4E5969] inline-flex items-center gap-1" @click="connectVm(session?.task_id || undefined)">
            <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': loading }" />重连
          </button>
          <a v-if="session?.vnc_url" :href="session.vnc_url" target="_blank" rel="noopener" class="px-2 py-1.5 rounded-md border border-[#DEE0E3] text-[#3370FF] hover:bg-[#EBF2FF] inline-flex items-center gap-1">
            <ExternalLink class="w-3.5 h-3.5" />全屏
          </a>
          <button v-if="session?.active" title="结束并关闭 VM 浏览器" :disabled="busy" class="px-2 py-1.5 rounded-md border border-[#F54A45]/40 text-[#F54A45] hover:bg-[#FEECEB] inline-flex items-center gap-1" @click="onRelease(true)">
            <Power class="w-3.5 h-3.5" />关浏览器
          </button>
          <button class="px-2.5 py-1.5 rounded-md bg-[#F2F3F5] hover:bg-[#E5E6EB] text-[#646A73] inline-flex items-center gap-1" @click="emit('close')">
            <X class="w-3.5 h-3.5" />关闭窗口
          </button>
        </div>
      </div>

      <VmMobileTopBar :agent="agent" :active="Boolean(session?.active)" :is-user-control="isUserControl" @close="emit('close')" @open-tools="mobileToolsOpen = true" />

      <div class="flex-1 min-h-0 flex overflow-hidden">
        <!-- 左侧：多浏览器窗口切换条 + 剪贴板粘贴条 + VM 实时画面（始终保活不掉线） -->
        <div class="flex-1 min-w-0 flex flex-col min-h-0 pb-[86px] lg:pb-0">
          <div v-if="(session?.tasks?.length || 0) > 1" class="hidden lg:flex px-3 sm:px-4 py-1.5 bg-[#EEF3FF] border-b border-[#D6E4FF] items-center gap-1.5 overflow-x-auto text-xs shrink-0">
            <span class="text-[11px] text-[#4E5969] font-medium shrink-0">浏览器窗口 ({{ session!.tasks!.length }})：</span>
            <button
              v-for="(t, idx) in session!.tasks"
              :key="t.task_id"
              type="button"
              :disabled="loading"
              class="px-2.5 py-1 rounded-full text-[11px] border transition shrink-0 max-w-[220px] truncate"
              :class="t.task_id === session?.task_id ? 'bg-[#3370FF] border-[#3370FF] text-white font-medium shadow-sm' : 'bg-white border-[#CBD7F0] text-[#1F2329] hover:border-[#3370FF]'"
              @click="connectVm(t.task_id)"
            >
              {{ t.owner_kind === 'main_agent' ? 'AI' : '手动' }} · {{ t.page_title || t.domain || `窗口 ${idx + 1}` }}
            </button>
          </div>
          <div v-if="session?.active" class="hidden lg:flex px-3 sm:px-4 py-1.5 bg-[#F7F9FF] border-b border-[#E2E8F5] items-center gap-2 text-xs shrink-0">
            <ClipboardPaste class="w-3.5 h-3.5 text-[#3370FF] shrink-0" />
            <span class="text-[#646A73] hidden xl:inline shrink-0">同步到 VM 剪贴板：</span>
            <input
              v-model="clipText"
              type="text"
              placeholder="输入中文、网址或验证码，写入后在画面按 Ctrl+V 粘贴"
              class="flex-1 min-w-0 px-2.5 py-1 rounded border border-[#D0D7E5] bg-white text-[16px] sm:text-xs focus:outline-none focus:border-[#3370FF]"
              @keydown.enter.prevent="onSendClipboard"
            />
            <button :disabled="sendingClip || !clipText" class="px-2.5 py-1 rounded bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium shrink-0" @click="onSendClipboard">
              {{ sendingClip ? '写入中...' : '写剪贴板' }}
            </button>
          </div>
          <div class="flex-1 bg-[#141824] relative overflow-hidden flex items-center justify-center">
            <div v-if="errorMsg" class="max-w-md bg-white rounded-xl p-5 text-center space-y-3 shadow-lg">
              <p class="text-sm font-medium text-[#F54A45]">{{ errorMsg }}</p>
              <div class="flex justify-center gap-2">
                <button class="px-3.5 py-1.5 rounded-md bg-[#3370FF] text-white text-xs" @click="connectVm()">重试连接</button>
                <button class="px-3.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#646A73] text-xs" @click="emit('close')">关闭</button>
              </div>
            </div>
            <div v-else-if="loading || !session?.vnc_url" class="text-white/85 text-xs flex items-center gap-2">
              <RefreshCw class="w-4 h-4 animate-spin text-[#60A5FA]" />
              正在通过加密隧道唤起并连接 @{{ agent.handle }} 的虚拟机浏览器，请稍候...
            </div>
            <iframe v-else :key="iframeKey" :src="session.vnc_url" class="w-full h-full border-0 bg-[#141824]" allow="clipboard-read; clipboard-write" />
          </div>
        </div>

        <!-- 右侧：本服 1v1 实时对话栏（边下指令边看左侧画面） -->
        <div class="min-h-0 h-full" :class="showChatDesktop ? 'hidden lg:flex' : 'hidden'">
          <VmSideChatPane
            :agent="agent"
            :is-user-control="isUserControl"
            :owner-name="ownerName"
            @release-before-send="onRelease(false)"
            @preview-image="previewUrl = $event"
            @toast="emit('toast', $event)"
          />
        </div>
      </div>

      <VmMobileDock :active="Boolean(session?.active)" :is-user-control="isUserControl" :busy="busy" :chat-open="mobileChatOpen"
        @takeover="onTakeover" @release="onRelease(false)" @toggle-chat="mobileChatOpen = !mobileChatOpen" @open-tools="mobileToolsOpen = true" />
      <VmMobileChatSheet :open="mobileChatOpen" :agent="agent" :is-user-control="isUserControl" :owner-name="ownerName"
        @close="mobileChatOpen = false" @release-before-send="onRelease(false)" @preview-image="previewUrl = $event" @toast="emit('toast', $event)" />
      <VmMobileToolsSheet v-model:clip-text="clipText" :open="mobileToolsOpen" :agent="agent" :session="session" :loading="loading" :sending-clip="sendingClip"
        @close="mobileToolsOpen = false" @send-clipboard="onSendClipboard" @select-window="connectVm($event)"
        @reconnect="connectVm(session?.task_id || undefined)" @release-close="onRelease(true); mobileToolsOpen = false" />

      <div v-if="previewUrl" class="fixed inset-0 bg-black/80 z-[60] flex items-center justify-center p-6" @click="previewUrl = null">
        <img :src="previewUrl" class="max-w-[92vw] max-h-[90vh] rounded-lg shadow-2xl object-contain" @click.stop />
      </div>
    </div>
  </div>
</template>
