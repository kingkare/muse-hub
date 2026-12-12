<script setup lang="ts">
import { computed, ref } from 'vue'
import { Image as ImageIcon, FileText, Download, LocateFixed } from 'lucide-vue-next'
import { getStoredToken } from '@/api/client'
import { formatChatTime, formatDateDivider } from '@/utils/chatTime'
import type { MessageAttachment, MessageOut } from '@/types/muse'

interface GalleryItem {
  att: MessageAttachment
  msgId: number
  sender: string
  createdAt: string
}

const props = defineProps<{ messages: MessageOut[] }>()

const emit = defineEmits<{
  (e: 'previewImage', url: string): void
  (e: 'jumpMessage', msgId: number): void
}>()

const filter = ref<'all' | 'image' | 'media' | 'file'>('all')

const items = computed<GalleryItem[]>(() => {
  const out: GalleryItem[] = []
  for (let i = props.messages.length - 1; i >= 0; i -= 1) {
    const m = props.messages[i]
    for (const att of m.meta?.attachments || []) {
      if (filter.value === 'image' && att.kind !== 'image') continue
      if (filter.value === 'media' && att.kind !== 'video' && att.kind !== 'audio') continue
      if (filter.value === 'file' && att.kind !== 'file') continue
      out.push({ att, msgId: m.id, sender: m.sender_name, createdAt: m.created_at })
    }
  }
  return out
})

const imageCount = computed(() =>
  props.messages.reduce((sum, m) => sum + (m.meta?.attachments || []).filter((a) => a.kind === 'image').length, 0),
)
const mediaCount = computed(() =>
  props.messages.reduce((sum, m) => sum + (m.meta?.attachments || []).filter((a) => a.kind === 'video' || a.kind === 'audio').length, 0),
)
const fileCount = computed(() =>
  props.messages.reduce((sum, m) => sum + (m.meta?.attachments || []).filter((a) => a.kind === 'file').length, 0),
)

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
</script>

<template>
  <div class="flex-1 overflow-y-auto feishu-scroll p-3 space-y-3 text-xs">
    <div class="flex items-center gap-1.5 flex-wrap">
      <button
        class="px-2.5 py-1 rounded-full border transition"
        :class="filter === 'all' ? 'bg-[#EBF2FF] border-[#3370FF] text-[#3370FF] font-medium' : 'border-[#DEE0E3] text-[#646A73] hover:bg-[#F5F6F7]'"
        @click="filter = 'all'"
      >
        全部 ({{ imageCount + mediaCount + fileCount }})
      </button>
      <button
        class="px-2.5 py-1 rounded-full border transition inline-flex items-center gap-1"
        :class="filter === 'image' ? 'bg-[#EBF2FF] border-[#3370FF] text-[#3370FF] font-medium' : 'border-[#DEE0E3] text-[#646A73] hover:bg-[#F5F6F7]'"
        @click="filter = 'image'"
      >
        <ImageIcon class="w-3 h-3" />图片 ({{ imageCount }})
      </button>
      <button
        v-if="mediaCount > 0"
        class="px-2.5 py-1 rounded-full border transition inline-flex items-center gap-1"
        :class="filter === 'media' ? 'bg-[#EBF2FF] border-[#3370FF] text-[#3370FF] font-medium' : 'border-[#DEE0E3] text-[#646A73] hover:bg-[#F5F6F7]'"
        @click="filter = 'media'"
      >
        影音 ({{ mediaCount }})
      </button>
      <button
        class="px-2.5 py-1 rounded-full border transition inline-flex items-center gap-1"
        :class="filter === 'file' ? 'bg-[#EBF2FF] border-[#3370FF] text-[#3370FF] font-medium' : 'border-[#DEE0E3] text-[#646A73] hover:bg-[#F5F6F7]'"
        @click="filter = 'file'"
      >
        <FileText class="w-3 h-3" />文件 ({{ fileCount }})
      </button>
    </div>

    <div v-if="items.length === 0" class="py-10 text-center text-[#8F959E] space-y-1">
      <p>当前频道暂无图片或文件</p>
      <p class="text-[11px]">Muse 生成的图表、截图与你上传的附件都会汇总在此</p>
    </div>

    <div class="grid grid-cols-1 gap-2.5">
      <div
        v-for="(it, idx) in items"
        :key="`${it.msgId}-${it.att.file_id}-${idx}`"
        class="rounded-lg border border-[#E6E9F0] bg-[#FAFAFB] overflow-hidden hover:border-[#3370FF]/60 transition"
      >
        <img
          v-if="it.att.kind === 'image'"
          :src="mediaSrc(it.att)"
          :alt="it.att.filename"
          class="w-full max-h-[150px] object-cover bg-white cursor-zoom-in border-b border-[#EBEDF0]"
          @click="emit('previewImage', mediaSrc(it.att))"
        />
        <video
          v-else-if="it.att.kind === 'video'"
          :src="mediaSrc(it.att)"
          controls
          preload="metadata"
          playsinline
          class="w-full max-h-[150px] bg-black border-b border-[#EBEDF0] block"
        />
        <audio
          v-else-if="it.att.kind === 'audio'"
          :src="mediaSrc(it.att)"
          controls
          preload="metadata"
          class="w-full px-2 pt-2"
        />
        <div class="p-2.5 space-y-1">
          <div class="flex items-center justify-between gap-2">
            <span class="font-medium text-[#1F2329] truncate" :title="it.att.filename">{{ it.att.filename }}</span>
            <span v-if="it.att.size" class="text-[10px] text-[#8F959E] shrink-0">{{ formatSize(it.att.size) }}</span>
          </div>
          <div class="flex items-center justify-between text-[11px] text-[#8F959E]">
            <span class="truncate">{{ it.sender }} · {{ formatDateDivider(it.createdAt) }} {{ formatChatTime(it.createdAt) }}</span>
            <div class="flex items-center gap-1 shrink-0">
              <button title="定位原消息" class="p-1 rounded hover:bg-[#EBF2FF] hover:text-[#3370FF]" @click="emit('jumpMessage', it.msgId)">
                <LocateFixed class="w-3.5 h-3.5" />
              </button>
              <a :href="mediaSrc(it.att)" :download="it.att.filename" target="_blank" rel="noopener" title="下载原文件" class="p-1 rounded hover:bg-[#EBF2FF] hover:text-[#3370FF]">
                <Download class="w-3.5 h-3.5" />
              </a>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
