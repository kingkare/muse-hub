<script setup lang="ts">
import { ref, watch } from 'vue'
import { Settings, Bell, KeyRound, Send, Save, X, Wifi, Terminal, Copy } from 'lucide-vue-next'
import { authApi, settingsApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { NotificationSettingsOut } from '@/types/muse'
import InviteCodeSection from './InviteCodeSection.vue'

const EVENT_OPTIONS = [
  { key: 'approval', label: '触发人工审批时' },
  { key: 'proactive_push', label: '定时任务主动汇报时' },
  { key: 'auth_expired', label: 'Muse Cookie 失效告警' },
]

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'toast', payload: { text: string; tone: 'info' | 'success' | 'error' }): void
}>()

const webhookPreview = ref('')
const webhookInput = ref('')
const webhookType = ref<NotificationSettingsOut['webhook_type']>('auto')
const webhookEvents = ref<string[]>(['approval', 'proactive_push', 'auth_expired'])
const savingHook = ref(false)
const testingHook = ref(false)
const oldPwd = ref('')
const newPwd = ref('')
const confirmPwd = ref('')
const savingPwd = ref(false)
const testProxy = ref('')
const savingProxy = ref(false)
const openaiKeyMask = ref('')
const newOpenaiKey = ref('')
const rotatingKey = ref(false)
const checkingNet = ref(false)
const netTargets = ref<Array<{ name: string; ok: boolean; status_code: number | null; latency_ms: number; error: string }>>([])

async function saveDefaultProxy() {
  savingProxy.value = true
  try {
    const saved = await settingsApi.update({ default_proxy: testProxy.value.trim() })
    testProxy.value = saved.default_proxy || ''
    emit('toast', { text: testProxy.value ? '全局默认代理已热保存生效' : '已切换为直连（清空默认代理）', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '保存代理失败', tone: 'error' })
  } finally {
    savingProxy.value = false
  }
}

async function rotateOpenaiKey() {
  rotatingKey.value = true
  try {
    const res = await settingsApi.rotateApiKey()
    newOpenaiKey.value = res.openai_api_key
    openaiKeyMask.value = 'sk-muse-***'
    emit('toast', { text: '已生成新的 OpenAI 兼容 API Key（仅展示一次，请立即复制）', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '生成 Key 失败', tone: 'error' })
  } finally {
    rotatingKey.value = false
  }
}

function copyText(text: string) {
  navigator.clipboard?.writeText(text).then(() => emit('toast', { text: '已复制到剪贴板', tone: 'success' })).catch(() => {})
}

async function runNetworkCheck() {
  checkingNet.value = true
  try {
    const res = await settingsApi.checkNetwork(testProxy.value.trim() || undefined)
    netTargets.value = res.targets || []
    emit('toast', {
      text: res.ok ? '网络连通正常，可顺畅连接 Meta Muse' : '部分节点不可达，请检查服务器网络或代理配置',
      tone: res.ok ? 'success' : 'error',
    })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '网络检测失败', tone: 'error' })
  } finally {
    checkingNet.value = false
  }
}

async function loadSettings() {
  try {
    const cfg = await settingsApi.get()
    webhookPreview.value = cfg.webhook_url || ''
    webhookInput.value = ''
    webhookType.value = cfg.webhook_type || 'auto'
    webhookEvents.value = cfg.webhook_events || []
    testProxy.value = cfg.default_proxy || ''
    openaiKeyMask.value = cfg.openai_api_key || ''
    newOpenaiKey.value = ''
  } catch {
    // ignore load errors
  }
}

function toggleEvent(key: string) {
  if (webhookEvents.value.includes(key)) webhookEvents.value = webhookEvents.value.filter((e) => e !== key)
  else webhookEvents.value = [...webhookEvents.value, key]
}

async function saveWebhook() {
  savingHook.value = true
  try {
    const patch: Partial<NotificationSettingsOut> = {
      webhook_type: webhookType.value,
      webhook_events: webhookEvents.value,
    }
    if (webhookInput.value.trim()) patch.webhook_url = webhookInput.value.trim()
    const saved = await settingsApi.update(patch)
    webhookPreview.value = saved.webhook_url
    webhookInput.value = ''
    emit('toast', { text: '手机告警 Webhook 设置已加密保存', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '保存失败', tone: 'error' })
  } finally {
    savingHook.value = false
  }
}

async function sendTest() {
  testingHook.value = true
  try {
    const res = await settingsApi.testWebhook()
    emit('toast', { text: res.delivered ? '测试通知已送达！请检查手机' : '发送未成功，请核对 Webhook 地址', tone: res.delivered ? 'success' : 'error' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '测试通知失败', tone: 'error' })
  } finally {
    testingHook.value = false
  }
}

async function changePassword() {
  if (newPwd.value.length < 6) {
    emit('toast', { text: '新密码至少 6 位', tone: 'error' })
    return
  }
  if (newPwd.value !== confirmPwd.value) {
    emit('toast', { text: '两次输入的新密码不一致', tone: 'error' })
    return
  }
  savingPwd.value = true
  try {
    await authApi.changePassword(oldPwd.value, newPwd.value)
    oldPwd.value = newPwd.value = confirmPwd.value = ''
    emit('toast', { text: '管理员密码已更新，下次登录请使用新密码', tone: 'success' })
  } catch (err) {
    emit('toast', { text: err instanceof ApiError ? err.message : '修改密码失败', tone: 'error' })
  } finally {
    savingPwd.value = false
  }
}

watch(() => props.open, (v) => { if (v) loadSettings() })
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/50 flex items-center justify-center p-2.5 z-50">
    <div class="w-full max-w-[560px] max-h-[90dvh] rounded-xl bg-white shadow-2xl border border-[#DEE0E3] flex flex-col overflow-hidden">
      <div class="px-5 py-3.5 border-b border-[#EBEDF0] flex items-center justify-between shrink-0">
        <div class="flex items-center gap-2 font-semibold text-[#1F2329] text-[15px]">
          <Settings class="w-4 h-4 text-[#3370FF]" />系统设置与手机告警
        </div>
        <button class="p-1 rounded hover:bg-[#F2F3F5] text-[#8F959E]" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>

      <div class="flex-1 overflow-y-auto feishu-scroll p-5 space-y-5 text-xs">
        <section class="p-4 rounded-xl border border-[#E4E7EE] bg-[#FAFAFB] space-y-2.5">
          <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#1F2329]">
            <Wifi class="w-4 h-4 text-[#00B96B]" />全局默认代理与网络测速（热生效，无需重启）
          </div>
          <div class="flex items-center gap-2">
            <input v-model="testProxy" type="text" placeholder="留空直连（海外推荐）；国内可填 http://host.docker.internal:7897 或 socks5://..." class="flex-1 min-w-0 px-3 py-2 rounded-md border border-[#DEE0E3] bg-white text-[14px] sm:text-xs focus:outline-none focus:border-[#3370FF]" />
            <button :disabled="savingProxy" class="px-3 py-2 rounded-md bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium shrink-0" @click="saveDefaultProxy">{{ savingProxy ? '保存...' : '保存代理' }}</button>
            <button :disabled="checkingNet" class="px-3 py-2 rounded-md bg-[#00B96B] hover:bg-[#009A58] disabled:opacity-50 text-white font-medium shrink-0" @click="runNetworkCheck">{{ checkingNet ? '检测...' : '测速' }}</button>
          </div>
          <div v-if="netTargets.length" class="flex flex-wrap gap-2 pt-0.5">
            <span v-for="t in netTargets" :key="t.name" class="px-2.5 py-1 rounded-full text-[11px] font-medium border" :class="t.ok ? 'bg-[#E8F8E5] border-[#B7EB8F] text-[#237804]' : 'bg-[#FEECEB] border-[#FECACA] text-[#CF1322]'">
              {{ t.name }} · {{ t.ok ? `HTTP ${t.status_code} · ${t.latency_ms}ms` : `失败 (${t.error || '超时'})` }}
            </span>
          </div>
        </section>

        <section class="p-4 rounded-xl border border-[#E4E7EE] bg-[#FAFAFB] space-y-2.5">
          <div class="flex items-center justify-between gap-2">
            <span class="flex items-center gap-1.5 font-semibold text-[13px] text-[#1F2329]"><Terminal class="w-4 h-4 text-[#7B61FF]" />OpenAI 兼容 API 网关 (/v1)</span>
            <button :disabled="rotatingKey" class="px-3 py-1 rounded-md bg-[#7B61FF] hover:bg-[#6549E8] disabled:opacity-50 text-white font-medium text-[11px]" @click="rotateOpenaiKey">{{ rotatingKey ? '生成中...' : openaiKeyMask ? '轮换 API Key' : '生成 API Key' }}</button>
          </div>
          <p class="text-[11px] text-[#646A73]">供 Cursor / Cherry Studio / OpenClaw 接入：Base URL 填当前站点 <code class="px-1 bg-white rounded border">/v1</code>，模型填 <code class="px-1 bg-white rounded border">muse-pool</code> 或 <code class="px-1 bg-white rounded border">muse:handle</code>。</p>
          <div v-if="newOpenaiKey" class="p-2.5 rounded-lg bg-[#FFF7E6] border border-[#FFD591] space-y-1">
            <div class="text-[11px] text-[#AD4E00] font-medium">新密钥仅显示这一次，请立即保存：</div>
            <div class="flex items-center gap-2"><code class="flex-1 truncate font-mono text-[11px] bg-white px-2 py-1 rounded border">{{ newOpenaiKey }}</code><button class="px-2 py-1 rounded bg-[#3370FF] text-white inline-flex items-center gap-1 text-[11px]" @click="copyText(newOpenaiKey)"><Copy class="w-3 h-3" />复制</button></div>
          </div>
          <p v-else-if="openaiKeyMask" class="text-[11px] text-[#237804] bg-[#E8F8E5] px-2.5 py-1 rounded">已启用：{{ openaiKeyMask }}（密文存储）</p>
        </section>

        <section class="p-4 rounded-xl border border-[#E4E7EE] bg-[#FAFAFB] space-y-3">
          <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#1F2329]">
            <Bell class="w-4 h-4 text-[#3370FF]" />手机端外部推送（Webhook）
          </div>
          <p v-if="webhookPreview" class="text-[11px] text-[#237804] bg-[#E8F8E5] px-2.5 py-1 rounded">已配置：{{ webhookPreview }}（已加密存储）</p>
          <div class="space-y-2">
            <input v-model="webhookInput" type="url" placeholder="粘贴飞书 / 企微 / Bark / 通用 Webhook URL（留空则保持当前）" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] bg-white text-[14px] sm:text-xs focus:outline-none focus:border-[#3370FF]" />
            <div class="flex items-center gap-2">
              <span class="text-[#646A73] shrink-0">通道类型：</span>
              <select v-model="webhookType" class="px-2.5 py-1.5 rounded-md border border-[#DEE0E3] bg-white">
                <option value="auto">自动识别（推荐）</option>
                <option value="feishu">飞书机器人</option>
                <option value="wecom">企业微信</option>
                <option value="bark">Bark (iOS)</option>
                <option value="generic">通用 JSON</option>
              </select>
            </div>
            <div class="flex flex-wrap gap-2 pt-1">
              <label v-for="ev in EVENT_OPTIONS" :key="ev.key" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-[#DEE0E3] bg-white cursor-pointer">
                <input type="checkbox" :checked="webhookEvents.includes(ev.key)" @change="toggleEvent(ev.key)" />
                <span>{{ ev.label }}</span>
              </label>
            </div>
          </div>
          <div class="flex items-center justify-end gap-2 pt-1">
            <button :disabled="testingHook" class="px-3 py-1.5 rounded-md border border-[#3370FF] text-[#3370FF] hover:bg-[#EBF2FF] disabled:opacity-50 inline-flex items-center gap-1 font-medium" @click="sendTest">
              <Send class="w-3.5 h-3.5" />{{ testingHook ? '发送中...' : '发测试通知' }}
            </button>
            <button :disabled="savingHook" class="px-3.5 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white inline-flex items-center gap-1 font-medium" @click="saveWebhook">
              <Save class="w-3.5 h-3.5" />{{ savingHook ? '保存中...' : '保存配置' }}
            </button>
          </div>
        </section>

        <InviteCodeSection @toast="emit('toast', $event)" />

        <form class="p-4 rounded-xl border border-[#E4E7EE] bg-[#FAFAFB] space-y-2.5" @submit.prevent="changePassword">
          <div class="flex items-center gap-1.5 font-semibold text-[13px] text-[#1F2329]">
            <KeyRound class="w-4 h-4 text-[#FF8800]" />修改面板管理员密码
          </div>
          <input v-model="oldPwd" type="password" required placeholder="当前密码" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] bg-white text-[14px] sm:text-xs focus:outline-none focus:border-[#3370FF]" />
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input v-model="newPwd" type="password" required minlength="6" placeholder="新密码（至少 6 位）" class="px-3 py-2 rounded-md border border-[#DEE0E3] bg-white text-[14px] sm:text-xs focus:outline-none focus:border-[#3370FF]" />
            <input v-model="confirmPwd" type="password" required minlength="6" placeholder="确认新密码" class="px-3 py-2 rounded-md border border-[#DEE0E3] bg-white text-[14px] sm:text-xs focus:outline-none focus:border-[#3370FF]" />
          </div>
          <div class="flex justify-end pt-1">
            <button type="submit" :disabled="savingPwd" class="px-3.5 py-1.5 rounded-md bg-[#1F2329] hover:bg-black disabled:opacity-50 text-white font-medium">
              {{ savingPwd ? '修改中...' : '确认修改密码' }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>
