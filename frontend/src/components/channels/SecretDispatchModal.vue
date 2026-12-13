<script setup lang="ts">
import { ref, watch } from 'vue'
import { X, Lock, Eye, EyeOff, ShieldAlert } from 'lucide-vue-next'
import { channelApi } from '@/api/endpoints'
import { ApiError } from '@/api/client'
import type { AgentOut, ChannelOut, MessageOut } from '@/types/muse'

const props = defineProps<{ open: boolean; channel: ChannelOut | null; agents: AgentOut[] }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'sent', msg: MessageOut): void }>()

const targetAgentId = ref<number | ''>('')
const label = ref('邮箱登录凭证')
const account = ref('')
const secret = ref('')
const note = ref('')
const showSecret = ref(false)
const submitting = ref(false)
const errorMsg = ref('')

const LABEL_PRESETS = ['邮箱登录凭证', '一次性验证码', '网站账号密码', 'API Key / Token']

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) {
      account.value = ''
      secret.value = ''
      note.value = ''
      showSecret.value = false
      errorMsg.value = ''
      return
    }
    if (props.channel?.channel_type === 'dm' && props.channel.dm_agent_id) {
      targetAgentId.value = props.channel.dm_agent_id
    } else if (props.agents.length) {
      targetAgentId.value = props.agents[0].id
    }
  },
)

async function submit() {
  if (!props.channel || !targetAgentId.value || !secret.value.trim()) return
  submitting.value = true
  errorMsg.value = ''
  try {
    const msg = await channelApi.secretDispatch(props.channel.id, {
      target_agent_id: Number(targetAgentId.value),
      label: label.value.trim() || '敏感凭证',
      account: account.value.trim() || undefined,
      secret: secret.value,
      note: note.value.trim() || undefined,
    })
    emit('sent', msg)
    emit('close')
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '密文投递失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div v-if="open" class="fixed inset-0 bg-black/45 flex items-center justify-center p-4 z-50">
    <div class="w-full max-w-md rounded-xl bg-white shadow-2xl border border-[#DEE0E3] overflow-hidden">
      <div class="px-5 py-3.5 bg-gradient-to-r from-[#1B2336] to-[#2B3A63] text-white flex items-center justify-between">
        <div class="flex items-center gap-2">
          <Lock class="w-4 h-4 text-[#93C5FD]" />
          <div>
            <h2 class="text-[14px] font-semibold">阅后即焚 · 定向安全凭证投递</h2>
            <p class="text-[11px] text-white/70">密码与验证码绝不落库、不进群聊明文，仅投给下方指定成员</p>
          </div>
        </div>
        <button class="text-white/70 hover:text-white p-1" @click="emit('close')"><X class="w-4 h-4" /></button>
      </div>

      <form class="p-5 space-y-3 text-xs" @submit.prevent="submit">
        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">仅投递给哪个成员</label>
          <select v-model="targetAgentId" required class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] bg-white focus:outline-none focus:border-[#3370FF]">
            <option v-for="a in agents" :key="a.id" :value="a.id">@{{ a.handle }} · {{ a.display_name }}</option>
          </select>
        </div>

        <div class="space-y-1.5">
          <label class="text-[#646A73] font-medium">凭证用途</label>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="p in LABEL_PRESETS"
              :key="p"
              type="button"
              class="px-2 py-0.5 rounded-full text-[11px] border transition"
              :class="label === p ? 'bg-[#3370FF] border-[#3370FF] text-white' : 'bg-[#F5F8FF] border-[#DCE5FA] text-[#3370FF]'"
              @click="label = p"
            >
              {{ p }}
            </button>
          </div>
        </div>

        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">账号 / 邮箱（可选，群内自动打码显示）</label>
          <input v-model="account" type="text" placeholder="例如 user@example.com" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]" />
        </div>

        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">密码 / 验证码 / Token（必填，阅后即焚）</label>
          <div class="relative">
            <input
              v-model="secret"
              :type="showSecret ? 'text' : 'password'"
              required
              placeholder="输入密码或 6 位验证码"
              class="w-full pl-3 pr-9 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]"
            />
            <button type="button" class="absolute right-2.5 top-2 text-[#8F959E] hover:text-[#1F2329]" @click="showSecret = !showSecret">
              <EyeOff v-if="showSecret" class="w-4 h-4" /><Eye v-else class="w-4 h-4" />
            </button>
          </div>
        </div>

        <div class="space-y-1">
          <label class="text-[#646A73] font-medium">附加说明（可选）</label>
          <input v-model="note" type="text" placeholder="例如：仅用于登录验证，完成后请回报" class="w-full px-3 py-2 rounded-md border border-[#DEE0E3] focus:outline-none focus:border-[#3370FF]" />
        </div>

        <p v-if="errorMsg" class="text-[#F54A45] bg-[#FEECEB] px-3 py-2 rounded-md flex items-center gap-1.5">
          <ShieldAlert class="w-3.5 h-3.5 shrink-0" />{{ errorMsg }}
        </p>

        <div class="flex justify-end gap-2 pt-2">
          <button type="button" class="px-3.5 py-1.5 rounded-md border border-[#DEE0E3] text-[#646A73] hover:bg-[#F5F6F7]" @click="emit('close')">取消</button>
          <button type="submit" :disabled="submitting || !secret.trim()" class="px-4 py-1.5 rounded-md bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-50 text-white font-medium inline-flex items-center gap-1.5">
            <Lock class="w-3.5 h-3.5" />{{ submitting ? '加密投递中...' : '立即安全投递' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
