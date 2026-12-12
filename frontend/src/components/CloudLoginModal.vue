<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { X, ExternalLink, RefreshCw, CheckCircle2, Globe, Keyboard, RotateCcw, Trash2 } from 'lucide-vue-next'
import { cloudLoginApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, CloudLoginStatusOut } from '@/types/muse'

const props = defineProps<{
  agent: AgentOut | null
  mode?: 'login' | 'browse'
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'captured', msg: string): void
}>()

const loading = ref(false)
const refreshing = ref(false)
const sendingText = ref(false)
const quickInput = ref('')
const errorMsg = ref('')
const session = ref<CloudLoginStatusOut | null>(null)
let pollTimer: number | null = null

async function sendQuickText(pressEnter = false) {
  const val = quickInput.value
  if (!props.agent || !val || sendingText.value) return
  sendingText.value = true
  errorMsg.value = ''
  try {
    await cloudLoginApi.typeText(props.agent.id, val, pressEnter)
    quickInput.value = ''
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '填入失败，请先点击下方画面中的输入框'
  } finally {
    sendingText.value = false
  }
}

function clearPoll() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function startBrowser(resetProfile = false) {
  if (!props.agent || loading.value) return
  if (resetProfile && !window.confirm('将清空该成员云端浏览器缓存与旧登录态并重新打开，确认继续？')) return
  loading.value = true
  errorMsg.value = ''
  clearPoll()
  session.value = null
  try {
    session.value = await cloudLoginApi.start(props.agent.id, props.mode || 'login', resetProfile)
    pollTimer = window.setInterval(pollStatus, props.mode === 'browse' ? 5000 : 2000)
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '启动云端浏览器失败'
  } finally {
    loading.value = false
  }
}

async function pollStatus() {
  if (!props.agent) return
  try {
    const st = await cloudLoginApi.status(props.agent.id)
    session.value = st
    if (st.status === 'captured' && props.mode !== 'browse') {
      clearPoll()
      emit('captured', st.message || `已自动捕获 @${props.agent.handle} 的登录态并上线`)
      window.setTimeout(() => emit('close'), 900)
    } else if (st.status === 'failed' || st.status === 'closed') {
      clearPoll()
    }
  } catch {
    // ignore transient poll errors
  }
}

async function handleClose() {
  clearPoll()
  if (props.agent && session.value?.active) {
    await cloudLoginApi.stop(props.agent.id).catch(() => {})
  }
  session.value = null
  emit('close')
}

async function handleSilentRefresh() {
  if (!props.agent) return
  refreshing.value = true
  errorMsg.value = ''
  try {
    await cloudLoginApi.refresh(props.agent.id)
    clearPoll()
    emit('captured', `已通过云端隔离目录自动续期 @${props.agent.handle}`)
    emit('close')
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '静默续期失败，请在下方重新登录'
  } finally {
    refreshing.value = false
  }
}

watch(
  () => [props.agent?.id, props.mode] as const,
  ([id]) => {
    clearPoll()
    session.value = null
    errorMsg.value = ''
    if (id) startBrowser()
  },
  { immediate: true },
)

onUnmounted(clearPoll)
</script>

<template>
  <div v-if="agent" class="fixed inset-0 bg-black/55 flex items-center justify-center p-0 sm:p-3 z-50">
    <div class="w-full max-w-[1160px] h-[100dvh] sm:h-[88vh] rounded-none sm:rounded-xl bg-white shadow-2xl border-0 sm:border border-[#DEE0E3] flex flex-col overflow-hidden">
      <div class="px-5 py-3 border-b border-[#EBEDF0] flex items-center justify-between gap-3 shrink-0">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-[#EBF2FF] text-[#3370FF] flex items-center justify-center shrink-0">
            <Globe class="w-4 h-4" />
          </div>
          <div class="min-w-0">
            <h2 class="text-[14px] font-semibold text-[#1F2329] truncate">
              {{ mode === 'browse' ? '官方 Muse 隔离网页' : '云端隔离浏览器登录' }} · @{{ agent.handle }}（{{ agent.display_name }}）
            </h2>
            <p class="text-[11px] text-[#8F959E] truncate">
              {{ session?.message || '每个成员拥有独立隔离目录，互不串号；登录成功自动抓取 Cookie 并入库' }}
            </p>
          </div>
        </div>
        <div class="flex items-center gap-1.5 sm:gap-2 shrink-0 text-xs flex-wrap justify-end">
          <button
            :disabled="loading"
            title="重启当前云端浏览器窗口（保留已有档案）"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#1F2329] hover:bg-[#F5F6F7] disabled:opacity-60"
            @click="startBrowser(false)"
          >
            <RotateCcw class="w-3.5 h-3.5" />
            重开浏览器
          </button>
          <button
            v-if="session?.has_profile"
            :disabled="loading"
            title="清空该成员旧登录缓存并重新打开空白浏览器（用于切换账号）"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-[#FECACA] text-[#D93025] hover:bg-[#FEECEB] disabled:opacity-60"
            @click="startBrowser(true)"
          >
            <Trash2 class="w-3.5 h-3.5" />
            清缓存重登
          </button>
          <button
            v-if="session?.has_profile"
            :disabled="refreshing"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#1F2329] hover:bg-[#F5F6F7] disabled:opacity-60"
            @click="handleSilentRefresh"
          >
            <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': refreshing }" />
            静默续期
          </button>
          <a
            v-if="session?.vnc_url"
            :href="session.vnc_url"
            target="_blank"
            rel="noopener"
            class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#3370FF] hover:bg-[#EBF2FF]"
          >
            <ExternalLink class="w-3.5 h-3.5" />
            新标签全屏
          </a>
          <button
            class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-[#F5F6F7] hover:bg-[#EBEDF0] text-[#646A73]"
            @click="handleClose"
          >
            <X class="w-3.5 h-3.5" />
            关闭
          </button>
        </div>
      </div>

      <!-- 中文输入法无痛远程输入条（先点下方输入框，再在这里输入/粘贴填入） -->
      <div
        v-if="session?.vnc_url && session?.status !== 'captured'"
        class="px-5 py-2 bg-[#F7F9FF] border-b border-[#E2E8F5] flex items-center gap-2 text-xs shrink-0"
      >
        <Keyboard class="w-4 h-4 text-[#3370FF] shrink-0" />
        <span class="text-[#646A73] shrink-0 hidden sm:inline">先点画面里的输入框，再在此输入/粘贴：</span>
        <input
          v-model="quickInput"
          type="text"
          placeholder="直接粘贴邮箱 / 密码 / 验证码（不受中文输入法限制）"
          class="flex-1 min-w-0 px-3 py-1.5 rounded-md border border-[#D0D7E5] bg-white text-[16px] sm:text-xs focus:outline-none focus:border-[#3370FF]"
          @keydown.enter.prevent="sendQuickText(false)"
        />
        <button
          :disabled="sendingText || !quickInput"
          class="px-3 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium shrink-0"
          @click="sendQuickText(false)"
        >
          {{ sendingText ? '填入中...' : '填入' }}
        </button>
        <button
          :disabled="sendingText || !quickInput"
          class="px-2.5 py-1.5 rounded-md border border-[#3370FF] text-[#3370FF] hover:bg-[#EBF2FF] disabled:opacity-50 font-medium shrink-0"
          @click="sendQuickText(true)"
        >
          填入并回车
        </button>
      </div>

      <div class="flex-1 bg-[#1B2336] relative overflow-hidden flex items-center justify-center">
        <div v-if="session?.status === 'captured'" class="text-center text-white space-y-2 p-6">
          <CheckCircle2 class="w-12 h-12 text-[#2EA121] mx-auto" />
          <p class="text-base font-semibold">登录态已自动抓取并加密上线！</p>
          <p class="text-xs text-white/70">窗口即将自动关闭，后续过期将由服务器自动尝试静默续期</p>
        </div>
        <div v-else-if="errorMsg" class="max-w-md bg-white rounded-xl p-5 text-center space-y-3">
          <p class="text-sm font-medium text-[#F54A45]">{{ errorMsg }}</p>
          <div class="flex justify-center gap-2">
            <button class="px-3.5 py-1.5 rounded-md bg-[#3370FF] text-white text-xs" @click="startBrowser(false)">重开浏览器</button>
            <button class="px-3.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#646A73] text-xs" @click="handleClose">关闭</button>
          </div>
        </div>
        <div v-else-if="!loading && (session?.status === 'closed' || session?.status === 'failed')" class="max-w-md bg-white rounded-xl p-5 text-center space-y-3">
          <p class="text-sm font-medium text-[#1F2329]">{{ session?.message || '云端浏览器已关闭' }}</p>
          <div class="flex justify-center gap-2">
            <button class="px-3.5 py-1.5 rounded-md bg-[#3370FF] text-white text-xs font-medium" @click="startBrowser(false)">重新打开浏览器</button>
            <button class="px-3.5 py-1.5 rounded-md border border-[#FECACA] text-[#D93025] text-xs font-medium" @click="startBrowser(true)">清缓存换号登录</button>
          </div>
        </div>
        <div v-else-if="loading || !session?.vnc_url" class="text-white/80 text-xs flex items-center gap-2">
          <RefreshCw class="w-4 h-4 animate-spin" />
          正在服务器上启动独立隔离浏览器，请稍候 2～3 秒...
        </div>
        <iframe v-else :src="session.vnc_url" class="w-full h-full border-0 bg-white" allow="clipboard-read; clipboard-write" />
      </div>
    </div>
  </div>
</template>
