<script setup lang="ts">
import { computed, ref } from 'vue'
import { Copy, Check, Reply, Trash2, Lock, ExternalLink, FileText, CheckCircle2, RotateCcw, Pin, Download, Film, Music } from 'lucide-vue-next'
import { getStoredToken } from '@/api/client'
import { parseMarkdownBlocks } from '@/utils/markdown'
import type { MessageAttachment, MessageOut } from '@/types/muse'

const props = defineProps<{ msg: MessageOut }>()

const emit = defineEmits<{
  (e: 'quote', msg: MessageOut): void
  (e: 'pinMemory', msg: MessageOut): void
  (e: 'delete', msgId: number): void
  (e: 'choose', payload: { messageId: number; option: string; widgetId?: string | null }): void
  (e: 'previewImage', url: string): void
  (e: 'retry', payload: { messageId: number; agentId?: number }): void
}>()

const copiedFull = ref(false)
const copiedCodeIdx = ref<number | null>(null)
const isHuman = computed(() => props.msg.sender_type === 'human')
const blocks = computed(() => parseMarkdownBlocks(props.msg.content))
const choices = computed(() => props.msg.meta?.choices || [])
const attachments = computed(() => props.msg.meta?.attachments || [])
const receipt = computed(() => props.msg.meta?.secret_receipt || null)
const card = computed(() => props.msg.meta?.card || null)

function mediaSrc(att: MessageAttachment): string {
  const token = getStoredToken()
  if (!token) return att.url
  if (!att.url.startsWith('/api/media/') && !att.url.startsWith('/api/agents/')) return att.url
  return `${att.url}${att.url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}`
}

function formatSize(bytes?: number): string {
  if (!bytes) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function extLabel(name: string): string {
  const idx = name.lastIndexOf('.')
  return idx > 0 ? name.slice(idx + 1, idx + 6).toUpperCase() : 'FILE'
}

async function copyText(val: string, idx?: number) {
  await navigator.clipboard.writeText(val).catch(() => {})
  if (idx === undefined) {
    copiedFull.value = true
    window.setTimeout(() => (copiedFull.value = false), 1500)
  } else {
    copiedCodeIdx.value = idx
    window.setTimeout(() => (copiedCodeIdx.value = null), 1500)
  }
}
</script>

<template>
  <div tabindex="0" class="group/msg relative inline-block max-w-[92%] sm:max-w-[85%] space-y-2 focus:outline-none" :class="isHuman ? 'text-left' : ''">
    <!-- 阅后即焚安全凭证脱敏回执卡 -->
    <div
      v-if="msg.msg_type === 'secret_receipt' || receipt"
      class="rounded-xl border border-[#C7D2FE] bg-gradient-to-r from-[#1B2336] to-[#273352] text-white px-3.5 sm:px-4 py-3 shadow-md max-w-full sm:max-w-[440px] space-y-1.5 break-words"
    >
      <div class="flex items-center gap-2 text-xs font-semibold text-[#A5B4FC]">
        <Lock class="w-3.5 h-3.5 shrink-0" />
        <span>安全凭证已阅后即焚投递</span>
        <span class="ml-auto px-1.5 py-0.5 rounded bg-white/10 text-[10px] text-white/80">不落库</span>
      </div>
      <div class="text-[13px] font-medium">
        目标：@{{ receipt?.target_handle || '指定成员' }} · {{ receipt?.label || '敏感凭证' }}
      </div>
      <div v-if="receipt?.masked_account" class="text-xs text-white/75 font-mono break-all leading-relaxed">
        账号：{{ receipt.masked_account }} · 密码/验证码已脱敏销毁
      </div>
      <div v-else class="text-xs text-white/75">{{ msg.content }}</div>
    </div>

    <!-- 普通聊天气泡（主人靠右飞书蓝 / 智能体靠左精致白卡） -->
    <div
      v-else
      class="rounded-2xl px-3.5 py-2.5 text-[14px] leading-relaxed break-words shadow-[0_1px_3px_rgba(0,0,0,0.04)] space-y-2"
      :class="
        isHuman
          ? 'rounded-tr-sm bg-[#3370FF] text-white [&_strong]:text-white [&_a]:text-[#DBEAFE] [&_code]:bg-white/20 [&_code]:text-white'
          : 'rounded-tl-sm bg-white border border-[#E6E9F0] text-[#1F2329]'
      "
    >
      <template v-for="(blk, idx) in blocks" :key="idx">
        <!-- eslint-disable-next-line vue/no-v-html -->
        <div v-if="blk.kind === 'text'" class="space-y-0.5" v-html="blk.html" />
        <div v-else class="rounded-lg bg-[#161B26] text-[#E6EDF3] overflow-hidden border border-[#2B3347] my-1">
          <div class="px-3 py-1 bg-[#1F2636] text-[11px] text-[#94A3B8] flex items-center justify-between">
            <span class="font-mono">{{ blk.lang }}</span>
            <button class="inline-flex items-center gap-1 hover:text-white transition" @click="copyText(blk.content, idx)">
              <Check v-if="copiedCodeIdx === idx" class="w-3 h-3 text-[#34C724]" />
              <Copy v-else class="w-3 h-3" />
              {{ copiedCodeIdx === idx ? '已复制' : '复制' }}
            </button>
          </div>
          <pre class="p-3 text-[12px] font-mono overflow-x-auto feishu-scroll leading-relaxed"><code>{{ blk.content }}</code></pre>
        </div>
      </template>

      <!-- 双向图片 / 视频 / 音频 / 文件附件 -->
      <div v-if="attachments.length" class="flex flex-wrap gap-2 pt-1">
        <template v-for="att in attachments" :key="att.file_id">
          <img
            v-if="att.kind === 'image'"
            :src="mediaSrc(att)"
            :alt="att.filename"
            class="max-w-[240px] max-h-[180px] rounded-lg border border-[#DEE0E3] object-cover cursor-zoom-in hover:opacity-95 transition"
            @click="emit('previewImage', mediaSrc(att))"
          />
          <div
            v-else-if="att.kind === 'video'"
            class="rounded-xl border border-[#DCE3F0] bg-[#0F1420] overflow-hidden max-w-[320px] w-full"
          >
            <video
              :src="mediaSrc(att)"
              controls
              preload="metadata"
              playsinline
              class="w-full max-h-[220px] bg-black block"
            />
            <div class="px-2.5 py-1.5 bg-[#F7F9FC] text-[#1F2329] flex items-center justify-between gap-2 text-[11px]">
              <span class="inline-flex items-center gap-1 min-w-0 truncate">
                <Film class="w-3.5 h-3.5 text-[#3370FF] shrink-0" />
                <span class="truncate">{{ att.filename }}</span>
                <span v-if="att.size" class="text-[#8F959E] shrink-0">{{ formatSize(att.size) }}</span>
              </span>
              <a :href="mediaSrc(att)" :download="att.filename" target="_blank" rel="noopener" class="text-[#3370FF] hover:underline inline-flex items-center gap-0.5 shrink-0 font-medium">
                <Download class="w-3 h-3" />下载
              </a>
            </div>
          </div>
          <div
            v-else-if="att.kind === 'audio'"
            class="rounded-xl border border-[#E2E6F0] bg-[#F7F9FC] text-[#1F2329] p-2.5 max-w-[300px] w-full space-y-1.5"
          >
            <div class="flex items-center justify-between gap-2 text-[11px]">
              <span class="inline-flex items-center gap-1 min-w-0 truncate font-medium">
                <Music class="w-3.5 h-3.5 text-[#3370FF] shrink-0" />
                <span class="truncate">{{ att.filename }}</span>
              </span>
              <a :href="mediaSrc(att)" :download="att.filename" target="_blank" rel="noopener" class="text-[#3370FF] hover:underline shrink-0">下载</a>
            </div>
            <audio :src="mediaSrc(att)" controls preload="metadata" class="w-full h-8" />
          </div>
          <a
            v-else
            :href="mediaSrc(att)"
            :download="att.filename"
            target="_blank"
            rel="noopener"
            class="inline-flex items-center gap-2.5 px-3 py-2 rounded-xl bg-[#F5F7FB] border border-[#E2E6F0] text-xs text-[#1F2329] hover:border-[#3370FF] hover:bg-[#EBF2FF]/60 transition max-w-[280px]"
          >
            <span class="px-1.5 py-1 rounded-md bg-[#EBF2FF] text-[#3370FF] font-mono text-[10px] font-semibold shrink-0">{{ extLabel(att.filename) }}</span>
            <span class="min-w-0 flex-1">
              <span class="block truncate font-medium text-[#1F2329]">{{ att.filename }}</span>
              <span class="flex items-center gap-1.5 text-[10px] text-[#8F959E]">
                <span v-if="att.size">{{ formatSize(att.size) }}</span>
                <span v-if="att.source === 'vm_direct'" class="text-[#3370FF]">VM 直连下载</span>
              </span>
            </span>
            <Download class="w-3.5 h-3.5 text-[#3370FF] shrink-0" />
          </a>
        </template>
      </div>

      <!-- Meta 原生呈现卡（链接 / 浏览器任务） -->
      <div v-if="card && (card.title || card.url)" class="rounded-lg border border-[#DCE5FA] bg-[#F7F9FF] px-3 py-2 text-xs space-y-1">
        <div class="font-medium text-[#1F2329]">{{ card.title || 'Muse 互动卡片' }}</div>
        <div v-if="card.subtitle" class="text-[#646A73]">{{ card.subtitle }}</div>
        <a v-if="card.url" :href="card.url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 text-[#3370FF] hover:underline">
          <span>打开链接</span><ExternalLink class="w-3 h-3" />
        </a>
      </div>

      <!-- 失败提示快捷重试按钮 -->
      <div v-if="msg.meta?.retry_message_id" class="pt-1">
        <button
          class="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#EBF2FF] hover:bg-[#D6E4FF] text-[#245BDB] text-xs font-medium"
          @click="emit('retry', { messageId: msg.meta!.retry_message_id!, agentId: msg.meta?.failed_agent_id })"
        >
          <RotateCcw class="w-3 h-3" />重新生成
        </button>
      </div>
    </div>

    <!-- Meta 原生选择卡（可点击按钮组） -->
    <div v-for="(w, wi) in choices" :key="w.id || wi" class="flex flex-wrap gap-1.5 pt-0.5">
      <button
        v-for="opt in w.options"
        :key="opt"
        :disabled="Boolean(w.selected)"
        class="px-3 py-1.5 rounded-full text-xs font-medium border transition inline-flex items-center gap-1"
        :class="
          w.selected === opt
            ? 'bg-[#3370FF] border-[#3370FF] text-white shadow-sm'
            : w.selected
              ? 'bg-[#F5F6F7] border-[#EBEDF0] text-[#8F959E] cursor-not-allowed'
              : 'bg-white border-[#BFD5FF] text-[#245BDB] hover:bg-[#EBF2FF] hover:border-[#3370FF]'
        "
        @click="emit('choose', { messageId: msg.id, option: opt, widgetId: w.id })"
      >
        <CheckCircle2 v-if="w.selected === opt" class="w-3.5 h-3.5" />
        <span>{{ opt }}</span>
      </button>
    </div>

    <!-- 悬停 / 移动端轻触操作条（固定在气泡正上方外侧，绝不遮挡正文） -->
    <div
      class="opacity-0 group-hover/msg:opacity-100 group-focus-within/msg:opacity-100 transition-opacity absolute -top-7 flex items-center gap-0.5 px-1 py-0.5 rounded-md bg-white border border-[#DEE0E3] shadow-sm text-[#646A73] z-10"
      :class="isHuman ? 'left-0' : 'right-0'"
    >
      <button title="复制全文" class="p-1 rounded hover:bg-[#F2F3F5] hover:text-[#1F2329]" @click="copyText(msg.content)">
        <Check v-if="copiedFull" class="w-3 h-3 text-[#34C724]" /><Copy v-else class="w-3 h-3" />
      </button>
      <button title="引用回复" class="p-1 rounded hover:bg-[#F2F3F5] hover:text-[#3370FF]" @click="emit('quote', msg)">
        <Reply class="w-3 h-3" />
      </button>
      <button title="一键钉选到频道长期记忆" class="p-1 rounded hover:bg-[#EBF2FF] hover:text-[#3370FF]" @click="emit('pinMemory', msg)">
        <Pin class="w-3 h-3" />
      </button>
      <button title="删除单条" class="p-1 rounded hover:bg-[#FEECEB] hover:text-[#F54A45]" @click="emit('delete', msg.id)">
        <Trash2 class="w-3 h-3" />
      </button>
    </div>
  </div>
</template>
