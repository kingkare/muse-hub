<script setup lang="ts">
import { ref, watch } from 'vue'
import { Brain, FolderOpen, Save, RefreshCw, Users, Download, Folder, FileText, X, Upload, Trash2 } from 'lucide-vue-next'
import { workspaceApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, VmFileEntry } from '@/types/muse'

const PERSONA_FILES = ['SOUL.md', 'IDENTITY.md', 'USER.md', 'AGENTS.md', 'MEMORY.md'] as const
const SUBDIRS = [
  { key: 'your_files', label: 'your_files (产物)' },
  { key: '', label: '根目录' },
  { key: 'workspace', label: 'workspace' },
  { key: 'output', label: 'output' },
]

const props = defineProps<{ agent: AgentOut | null }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'saved', msg: string): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

const tab = ref<'persona' | 'files'>('persona')
const activeFile = ref<string>('SOUL.md')
const filesMap = ref<Record<string, string>>({})
const loadingPersona = ref(false)
const saving = ref(false)
const syncingAll = ref(false)
const subdir = ref('your_files')
const vmEntries = ref<VmFileEntry[]>([])
const loadingVm = ref(false)
const uploadingVm = ref(false)
const fileInputRef = ref<HTMLInputElement | null>(null)
const errMsg = ref('')

async function onUploadVmFile(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!props.agent || !file) return
  uploadingVm.value = true
  try {
    const res = await workspaceApi.uploadVmFile(props.agent.id, file, subdir.value || 'your_files')
    emit('toast', { text: `已上传 ${res.name} 到 VM (${res.path})`, tone: 'success' })
    await loadVmFiles()
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '上传到 VM 失败', tone: 'error' })
  } finally {
    uploadingVm.value = false
  }
}

async function onDeleteVmFile(item: VmFileEntry) {
  if (!props.agent || !window.confirm(`确认删除虚拟机文件 ${item.name}？`)) return
  try {
    await workspaceApi.deleteVmFile(props.agent.id, item.path)
    emit('toast', { text: `已删除 ${item.name}`, tone: 'success' })
    await loadVmFiles()
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '删除失败', tone: 'error' })
  }
}

async function loadPersona() {
  if (!props.agent) return
  loadingPersona.value = true
  errMsg.value = ''
  try {
    const res = await workspaceApi.readFiles(props.agent.id)
    filesMap.value = res.files || {}
  } catch (err) {
    errMsg.value = err instanceof ApiError ? err.message : '读取 VM 灵魂文件失败'
  } finally {
    loadingPersona.value = false
  }
}

async function saveCurrentFile() {
  if (!props.agent || saving.value) return
  saving.value = true
  try {
    await workspaceApi.writeFiles(props.agent.id, { [activeFile.value]: filesMap.value[activeFile.value] ?? '' })
    emit('saved', `已将 ${activeFile.value} 写入 @${props.agent.handle} 的 Muse VM`)
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '写入失败', tone: 'error' })
  } finally {
    saving.value = false
  }
}

async function syncUserToAll() {
  if (syncingAll.value) return
  syncingAll.value = true
  try {
    const res = await workspaceApi.syncUserProfile(filesMap.value['USER.md'] ?? '')
    const msg = `已同步 USER.md 至 ${res.synced_agent_ids.length} 个 Muse VM` + (res.failed.length ? `（${res.failed.length} 个失败）` : '')
    emit('toast', { text: msg, tone: res.failed.length ? 'info' : 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '全军团同步失败', tone: 'error' })
  } finally {
    syncingAll.value = false
  }
}

async function loadVmFiles(nextSubdir?: string) {
  if (!props.agent) return
  if (nextSubdir !== undefined) subdir.value = nextSubdir
  loadingVm.value = true
  errMsg.value = ''
  try {
    const res = await workspaceApi.listVmFiles(props.agent.id, subdir.value)
    vmEntries.value = res.files || []
  } catch (err) {
    errMsg.value = err instanceof ApiError ? err.message : '读取 VM 目录失败'
    vmEntries.value = []
  } finally {
    loadingVm.value = false
  }
}

function formatSize(bytes: number): string {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

watch(
  () => props.agent?.id,
  (id) => {
    if (!id) return
    tab.value = 'persona'
    activeFile.value = 'SOUL.md'
    loadPersona()
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="agent" class="fixed inset-0 bg-black/55 flex items-center justify-center p-0 sm:p-3 z-50">
    <div class="w-full max-w-[920px] h-[100dvh] sm:h-[86vh] rounded-none sm:rounded-xl bg-white shadow-2xl border-0 sm:border border-[#DEE0E3] flex flex-col overflow-hidden">
      <div class="px-4 py-3 border-b border-[#EBEDF0] flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div class="flex items-center gap-2 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#EEF2FF] text-[#3370FF] flex items-center justify-center shrink-0"><Brain class="w-4 h-4" /></div>
          <div class="min-w-0">
            <h2 class="text-[14px] font-semibold text-[#1F2329] truncate">{{ agent.display_name }} (@{{ agent.handle }}) · VM 灵魂与文件</h2>
            <p class="text-[11px] text-[#8F959E] truncate">直读直写 Meta Muse 虚拟机原生配置文件与工作区产物</p>
          </div>
        </div>
        <div class="flex items-center gap-1.5 text-xs shrink-0">
          <button class="px-2.5 py-1.5 rounded-md font-medium inline-flex items-center gap-1" :class="tab === 'persona' ? 'bg-[#EBF2FF] text-[#3370FF]' : 'text-[#646A73] hover:bg-[#F2F3F5]'" @click="tab = 'persona'; loadPersona()">
            <Brain class="w-3.5 h-3.5" />灵魂/记忆
          </button>
          <button class="px-2.5 py-1.5 rounded-md font-medium inline-flex items-center gap-1" :class="tab === 'files' ? 'bg-[#EBF2FF] text-[#3370FF]' : 'text-[#646A73] hover:bg-[#F2F3F5]'" @click="tab = 'files'; loadVmFiles()">
            <FolderOpen class="w-3.5 h-3.5" />VM 文件
          </button>
          <button class="p-1.5 rounded-md bg-[#F2F3F5] hover:bg-[#E5E6EB] text-[#646A73]" @click="emit('close')"><X class="w-4 h-4" /></button>
        </div>
      </div>

      <!-- Tab 1: 原生灵魂文件读写 -->
      <div v-if="tab === 'persona'" class="flex-1 min-h-0 flex flex-col">
        <div class="px-4 py-2 border-b border-[#EBEDF0] bg-[#FAFAFB] flex items-center gap-1.5 overflow-x-auto shrink-0 text-xs">
          <button
            v-for="name in PERSONA_FILES"
            :key="name"
            class="px-2.5 py-1 rounded-md font-mono shrink-0 border transition"
            :class="activeFile === name ? 'bg-[#3370FF] text-white border-[#3370FF]' : 'bg-white text-[#4E5969] border-[#DEE0E3] hover:border-[#3370FF]'"
            @click="activeFile = name"
          >
            {{ name }}
          </button>
          <button class="ml-auto px-2 py-1 rounded text-[#3370FF] hover:bg-[#EBF2FF] inline-flex items-center gap-1 shrink-0" :disabled="loadingPersona" @click="loadPersona">
            <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': loadingPersona }" />重读
          </button>
        </div>

        <div v-if="errMsg" class="px-4 py-2 bg-[#FEECEB] text-[#F54A45] text-xs">{{ errMsg }}</div>
        <div v-if="loadingPersona" class="flex-1 flex items-center justify-center text-xs text-[#8F959E] gap-2">
          <RefreshCw class="w-4 h-4 animate-spin text-[#3370FF]" />正在从 Meta VM 读取 5 个灵魂文件...
        </div>
        <textarea
          v-else
          v-model="filesMap[activeFile]"
          class="flex-1 w-full p-4 font-mono text-[14px] sm:text-[13px] leading-relaxed text-[#1F2329] bg-white focus:outline-none resize-none feishu-scroll"
          :placeholder="`${activeFile} 当前为空，可直接编辑并保存到 Muse VM...`"
        />

        <div class="px-4 py-2.5 border-t border-[#EBEDF0] bg-[#FAFAFB] flex items-center justify-between gap-2 flex-wrap text-xs shrink-0">
          <span class="text-[#8F959E]">{{ activeFile }} · {{ (filesMap[activeFile] || '').length }} 字符</span>
          <div class="flex items-center gap-2">
            <button
              v-if="activeFile === 'USER.md'"
              :disabled="syncingAll || loadingPersona"
              class="px-3 py-1.5 rounded-md border border-[#3370FF] text-[#3370FF] hover:bg-[#EBF2FF] disabled:opacity-50 font-medium inline-flex items-center gap-1"
              @click="syncUserToAll"
            >
              <Users class="w-3.5 h-3.5" />{{ syncingAll ? '同步中...' : '一键同步全军团 USER.md' }}
            </button>
            <button
              :disabled="saving || loadingPersona"
              class="px-3.5 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium inline-flex items-center gap-1"
              @click="saveCurrentFile"
            >
              <Save class="w-3.5 h-3.5" />{{ saving ? '保存中...' : `保存 ${activeFile} 到 VM` }}
            </button>
          </div>
        </div>
      </div>

      <!-- Tab 2: VM 文件浏览器 -->
      <div v-else class="flex-1 min-h-0 flex flex-col">
        <div class="px-4 py-2 border-b border-[#EBEDF0] bg-[#FAFAFB] flex items-center gap-1.5 overflow-x-auto shrink-0 text-xs">
          <button
            v-for="d in SUBDIRS"
            :key="d.key"
            class="px-2.5 py-1 rounded-md border shrink-0 transition"
            :class="subdir === d.key ? 'bg-[#3370FF] text-white border-[#3370FF]' : 'bg-white text-[#4E5969] border-[#DEE0E3] hover:border-[#3370FF]'"
            @click="loadVmFiles(d.key)"
          >
            {{ d.label }}
          </button>
          <input ref="fileInputRef" type="file" class="hidden" @change="onUploadVmFile" />
          <button class="ml-auto px-2.5 py-1 rounded bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium inline-flex items-center gap-1 shrink-0" :disabled="uploadingVm" @click="fileInputRef?.click()">
            <Upload class="w-3 h-3" />{{ uploadingVm ? '上传中...' : '上传文件' }}
          </button>
          <button class="px-2 py-1 rounded text-[#3370FF] hover:bg-[#EBF2FF] inline-flex items-center gap-1 shrink-0" :disabled="loadingVm" @click="loadVmFiles()">
            <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': loadingVm }" />刷新
          </button>
        </div>

        <div v-if="errMsg" class="px-4 py-2 bg-[#FEECEB] text-[#F54A45] text-xs">{{ errMsg }}</div>
        <div class="flex-1 overflow-y-auto feishu-scroll p-3 space-y-1.5 text-xs">
          <div v-if="loadingVm" class="py-12 text-center text-[#8F959E]">正在拉取 VM 目录...</div>
          <div v-else-if="vmEntries.length === 0" class="py-12 text-center text-[#8F959E]">当前目录暂无文件</div>
          <template v-else>
          <div
            v-for="item in vmEntries"
            :key="item.path"
            class="px-3 py-2 rounded-lg border border-[#EBEDF0] hover:border-[#3370FF]/60 bg-white flex items-center justify-between gap-2"
          >
            <button v-if="item.is_dir" class="flex items-center gap-2 min-w-0 text-left font-medium text-[#1F2329] hover:text-[#3370FF]" @click="loadVmFiles(item.path)">
              <Folder class="w-4 h-4 text-[#FF8800] shrink-0" /><span class="truncate">{{ item.name }}</span>
            </button>
            <div v-else class="flex items-center gap-2 min-w-0">
              <FileText class="w-4 h-4 text-[#3370FF] shrink-0" /><span class="truncate text-[#1F2329]">{{ item.name }}</span>
            </div>
            <div class="flex items-center gap-2 shrink-0 text-[11px] text-[#8F959E]">
              <span>{{ item.is_dir ? '目录' : formatSize(item.size) }}</span>
              <a v-if="!item.is_dir" :href="workspaceApi.downloadVmFileUrl(agent.id, item.path)" :download="item.name" target="_blank" rel="noopener" class="px-2 py-1 rounded bg-[#EBF2FF] text-[#3370FF] hover:bg-[#D6E4FF] inline-flex items-center gap-1 font-medium">
                <Download class="w-3 h-3" />下载
              </a>
              <button v-if="!item.is_dir" title="删除此产物文件" class="p-1 rounded text-[#8F959E] hover:text-[#F54A45] hover:bg-[#FEECEB]" @click="onDeleteVmFile(item)">
                <Trash2 class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>
