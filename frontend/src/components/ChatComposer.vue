<script setup lang="ts">
import { computed, ref } from 'vue'
import { AtSign, MessageCircle, ClipboardList, Send, ImagePlus, Lock, X, Paperclip } from 'lucide-vue-next'
import { mediaApi } from '@/api/endpoints'
import { ApiError, getStoredToken } from '@/api/client'
import type { AgentOut, ChannelOut, MessageAttachment } from '@/types/muse'

const props = defineProps<{
  channel: ChannelOut | null
  channelMembers: AgentOut[]
}>()

const emit = defineEmits<{
  (e: 'send', payload: { content: string; mode: 'chat' | 'discuss'; attachmentIds: string[] }): void
  (e: 'openCreateTask'): void
  (e: 'openSecret'): void
  (e: 'stopGenerating'): void
  (e: 'clearChannel'): void
  (e: 'toggleMute'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

const draft = ref('')
const showMentionMenu = ref(false)
const uploading = ref(false)
const pendingAttachments = ref<MessageAttachment[]>([])
const inputRef = ref<HTMLTextAreaElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)

const showSlashMenu = computed(() => /^\/[a-z]*$/i.test(draft.value.trim()))
const SLASH_COMMANDS = [
  { cmd: '/discuss ', label: '多智能体协作讨论', desc: '让群里多个 Muse 接力讨论方案' },
  { cmd: '/task', label: '派发结构化任务', desc: '打开任务卡片并指派负责人', action: 'task' },
  { cmd: '/secret', label: '阅后即焚密文投递', desc: '定向发邮箱/密码/验证码，不落盘', action: 'secret' },
  { cmd: '/clear', label: '清空当前频道记录', desc: '清理测试聊天记录，保留长期规则', action: 'clear' },
  { cmd: '/mute', label: '切换频道静音', desc: '暂停或恢复本群自动发言', action: 'mute' },
]

function insertText(text: string) {
  draft.value += text
  showMentionMenu.value = false
  inputRef.value?.focus()
}

function setQuote(sender: string, content: string) {
  const snippet = content.replace(/\s+/g, ' ').slice(0, 60)
  draft.value = `> ${sender}: ${snippet}\n${draft.value}`
  inputRef.value?.focus()
}

function runSlash(item: (typeof SLASH_COMMANDS)[number]) {
  if (item.action === 'task') {
    draft.value = ''
    emit('openCreateTask')
  } else if (item.action === 'secret') {
    draft.value = ''
    emit('openSecret')
  } else if (item.action === 'clear') {
    draft.value = ''
    emit('clearChannel')
  } else if (item.action === 'mute') {
    draft.value = ''
    emit('toggleMute')
  } else {
    draft.value = item.cmd
    inputRef.value?.focus()
  }
}

function mediaSrc(att: MessageAttachment): string {
  const token = getStoredToken()
  return token && att.url.startsWith('/api/media/') ? `${att.url}?token=${encodeURIComponent(token)}` : att.url
}

async function uploadFiles(files: FileList | File[]) {
  const list = Array.from(files)
  if (!list.length) return
  uploading.value = true
  try {
    for (const file of list.slice(0, 4)) {
      const uploaded = await mediaApi.upload(file)
      pendingAttachments.value.push(uploaded)
    }
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '上传附件失败，请稍后重试', tone: 'error' })
  } finally {
    uploading.value = false
    if (fileInputRef.value) fileInputRef.value.value = ''
  }
}

function onPaste(evt: ClipboardEvent) {
  const files = evt.clipboardData?.files
  if (files && files.length > 0) {
    evt.preventDefault()
    uploadFiles(files)
  }
}

function submitMessage() {
  const content = draft.value.trim()
  if ((!content && pendingAttachments.value.length === 0) || !props.channel) return
  const mode = content.toLowerCase().startsWith('/discuss') ? 'discuss' : 'chat'
  emit('send', {
    content: content || (pendingAttachments.value.length ? '请查看我发送的图片/文件' : ''),
    mode,
    attachmentIds: pendingAttachments.value.map((a) => a.file_id),
  })
  draft.value = ''
  pendingAttachments.value = []
  showMentionMenu.value = false
}

defineExpose({ insertText, setQuote })
</script>

<template>
  <div class="px-2.5 sm:px-5 pt-1.5 pb-2.5 sm:pb-4 bg-[#FAFAFB] shrink-0 relative">
    <!-- @ 提及菜单 -->
    <div v-if="showMentionMenu" class="absolute bottom-[108px] left-2.5 right-2.5 sm:left-5 sm:right-auto sm:w-60 rounded-xl bg-white border border-[#DEE0E3] shadow-xl py-1.5 z-30 text-xs">
      <div class="px-3 py-1 text-[11px] text-[#8F959E]">选择要提及的成员</div>
      <button v-for="m in channelMembers" :key="m.id" class="w-full px-3 py-2 hover:bg-[#F2F3F5] flex items-center gap-2 text-left" @click="insertText(`@${m.handle} `)">
        <span class="w-5 h-5 rounded-full bg-[#3370FF] text-white text-[10px] flex items-center justify-center shrink-0">{{ m.handle.slice(0, 2).toUpperCase() }}</span>
        <span class="font-medium text-[#1F2329] truncate">@{{ m.handle }}</span>
        <span class="ml-auto text-[10px] text-[#8F959E] truncate max-w-[80px]">{{ m.display_name }}</span>
      </button>
      <div class="my-1 border-t border-[#EBEDF0]" />
      <button class="w-full px-3 py-2 hover:bg-[#F2F3F5] flex items-center gap-2 text-left" @click="insertText('@all ')">
        <span class="w-5 h-5 rounded-full bg-[#EBF2FF] text-[#3370FF] text-[10px] font-semibold flex items-center justify-center shrink-0">@</span>
        <span class="font-medium text-[#1F2329]">所有人</span>
        <span class="ml-auto text-[10px] text-[#8F959E]">全群广播</span>
      </button>
    </div>

    <!-- / 快捷指令弹窗 -->
    <div v-if="showSlashMenu" class="absolute bottom-[108px] left-2.5 right-2.5 sm:left-5 sm:right-auto sm:w-72 rounded-xl bg-white border border-[#DEE0E3] shadow-xl py-1.5 z-30 text-xs">
      <div class="px-3 py-1 text-[11px] text-[#8F959E]">快捷指令</div>
      <button v-for="item in SLASH_COMMANDS" :key="item.cmd" class="w-full px-3 py-2 hover:bg-[#F2F3F5] text-left flex items-center justify-between gap-2" @click="runSlash(item)">
        <div>
          <div class="font-medium text-[#1F2329]">{{ item.cmd.trim() }} · {{ item.label }}</div>
          <div class="text-[11px] text-[#8F959E]">{{ item.desc }}</div>
        </div>
      </button>
    </div>

    <div class="rounded-xl border border-[#DCE0E8] bg-white focus-within:border-[#3370FF] focus-within:shadow-[0_0_0_2px_rgba(51,112,255,0.12)] transition overflow-hidden">
      <!-- 待发附件预览条 -->
      <div v-if="pendingAttachments.length || uploading" class="px-3 pt-2.5 flex flex-wrap items-center gap-2">
        <div v-for="(att, idx) in pendingAttachments" :key="att.file_id" class="relative group flex items-center gap-1.5 px-2 py-1 rounded-lg bg-[#F5F7FB] border border-[#E2E6F0] text-xs">
          <img v-if="att.kind === 'image'" :src="mediaSrc(att)" class="w-8 h-8 rounded object-cover" />
          <Paperclip v-else class="w-3.5 h-3.5 text-[#3370FF]" />
          <span class="max-w-[110px] truncate text-[#1F2329]">{{ att.filename }}</span>
          <button class="text-[#8F959E] hover:text-[#F54A45]" @click="pendingAttachments.splice(idx, 1)"><X class="w-3.5 h-3.5" /></button>
        </div>
        <span v-if="uploading" class="text-xs text-[#3370FF]">上传中...</span>
      </div>

      <textarea
        ref="inputRef"
        v-model="draft"
        rows="2"
        :placeholder="channel ? `发送给 ${channel.name}（@提及、/指令）` : '请先选择会话'"
        class="w-full px-3 sm:px-3.5 pt-2 pb-1 resize-none text-[16px] sm:text-[14px] text-[#1F2329] placeholder:text-[#8F959E] focus:outline-none leading-relaxed bg-transparent"
        @keydown.enter.exact.prevent="submitMessage"
        @paste="onPaste"
      />
      <div class="px-2.5 pb-2 pt-1 flex items-center justify-between gap-2">
        <div class="flex items-center gap-0.5 text-[#646A73] whitespace-nowrap overflow-x-auto">
          <input ref="fileInputRef" type="file" accept="image/*,video/mp4,video/webm,video/quicktime,audio/*,.pdf,.txt,.md,.csv,.json,.zip,.docx,.xlsx,.pptx" multiple class="hidden" @change="fileInputRef?.files && uploadFiles(fileInputRef.files)" />
          <button v-if="channel?.channel_type === 'group'" title="提及成员 (@)" class="w-7 h-7 rounded-md hover:bg-[#F2F3F5] hover:text-[#3370FF] flex items-center justify-center shrink-0 transition" @click="showMentionMenu = !showMentionMenu">
            <AtSign class="w-4 h-4" />
          </button>
          <button title="上传图片、视频或文件（也支持直接 Ctrl+V 粘贴）" class="h-7 px-2 rounded-md hover:bg-[#F2F3F5] hover:text-[#3370FF] flex items-center gap-1 text-xs shrink-0 transition" @click="fileInputRef?.click()">
            <ImagePlus class="w-3.5 h-3.5 shrink-0" /><span class="hidden sm:inline">传文件</span>
          </button>
          <button title="阅后即焚安全凭证投递（邮箱/密码/验证码）" class="h-7 px-2 rounded-md hover:bg-[#EEF2FF] hover:text-[#3730A3] flex items-center gap-1 text-xs shrink-0 transition" @click="emit('openSecret')">
            <Lock class="w-3.5 h-3.5 shrink-0" /><span class="hidden sm:inline">密文</span>
          </button>
          <button v-if="channel?.channel_type === 'group'" title="发起多智能体互聊" class="h-7 px-2 rounded-md hover:bg-[#EBF2FF] hover:text-[#3370FF] flex items-center gap-1 text-xs shrink-0 transition" @click="insertText('/discuss ')">
            <MessageCircle class="w-3.5 h-3.5 shrink-0" /><span class="hidden sm:inline">讨论</span>
          </button>
          <button title="派发结构化任务" class="h-7 px-2 rounded-md hover:bg-[#F2F3F5] hover:text-[#1F2329] flex items-center gap-1 text-xs shrink-0 transition" @click="emit('openCreateTask')">
            <ClipboardList class="w-3.5 h-3.5 shrink-0" /><span class="hidden sm:inline">派任务</span>
          </button>
        </div>
        <button :disabled="(!draft.trim() && !pendingAttachments.length) || !channel" title="发送 (Enter)" class="w-8 h-8 rounded-full text-white flex items-center justify-center shrink-0 transition" :class="(draft.trim() || pendingAttachments.length) ? 'bg-[#3370FF] hover:bg-[#2860E1] shadow-sm' : 'bg-[#C9D8FF] cursor-not-allowed'" @click="submitMessage">
          <Send class="w-3.5 h-3.5 translate-x-[0.5px]" />
        </button>
      </div>
    </div>
  </div>
</template>
