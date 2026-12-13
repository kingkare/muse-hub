<script setup lang="ts">
import { ref } from 'vue'
import { ArrowLeft, ArrowRight, Lock, Ticket, User } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'
import { ApiError } from '@/api/client'

const props = defineProps<{ initialCode: string }>()
const emit = defineEmits<{ (e: 'back'): void }>()
const auth = useAuthStore()

const inviteCode = ref(props.initialCode)
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const loading = ref(false)
const errorMsg = ref('')

async function onSubmit() {
  if (!inviteCode.value.trim()) {
    errorMsg.value = '请输入邀请码'
    return
  }
  if (username.value.trim().length < 3) {
    errorMsg.value = '用户名至少 3 个字符'
    return
  }
  if (password.value.length < 8) {
    errorMsg.value = '密码至少 8 位'
    return
  }
  if (password.value !== confirmPassword.value) {
    errorMsg.value = '两次输入的密码不一致'
    return
  }
  loading.value = true
  errorMsg.value = ''
  try {
    await auth.register(username.value.trim(), password.value, inviteCode.value.trim())
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '注册失败，请检查后端服务'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="min-h-screen bg-[#F5F6F7] flex items-center justify-center p-4">
    <div class="w-full max-w-[400px] bg-white rounded-2xl border border-[#DEE0E3] shadow-sm p-8 space-y-6">
      <div class="space-y-2 text-center">
        <div class="w-12 h-12 mx-auto rounded-xl bg-[#00B96B] text-white font-bold text-xl flex items-center justify-center shadow-sm">
          M
        </div>
        <h1 class="text-xl font-semibold text-[#1F2329]">接受邀请</h1>
        <p class="text-xs text-[#8F959E]">使用邀请码创建管理员账号，注册后拥有完整工作台权限</p>
      </div>

      <form class="space-y-4" @submit.prevent="onSubmit">
        <div class="space-y-1.5">
          <label class="block text-xs font-medium text-[#646A73]">邀请码</label>
          <div class="flex items-center gap-2 px-3 h-10 rounded-lg border border-[#DEE0E3] focus-within:border-[#00B96B] focus-within:ring-2 focus-within:ring-[#00B96B]/15 bg-white">
            <Ticket class="w-4 h-4 text-[#8F959E] shrink-0" />
            <input
              v-model="inviteCode"
              type="text"
              autocomplete="one-time-code"
              maxlength="32"
              placeholder="粘贴管理员发来的邀请码"
              class="w-full text-[16px] sm:text-sm text-[#1F2329] focus:outline-none bg-transparent uppercase"
            />
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="block text-xs font-medium text-[#646A73]">用户名</label>
          <div class="flex items-center gap-2 px-3 h-10 rounded-lg border border-[#DEE0E3] focus-within:border-[#00B96B] focus-within:ring-2 focus-within:ring-[#00B96B]/15 bg-white">
            <User class="w-4 h-4 text-[#8F959E] shrink-0" />
            <input
              v-model="username"
              type="text"
              maxlength="32"
              autocomplete="username"
              placeholder="3-32 位字母、数字、下划线或短横线"
              class="w-full text-[16px] sm:text-sm text-[#1F2329] focus:outline-none bg-transparent"
            />
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="block text-xs font-medium text-[#646A73]">密码</label>
          <div class="flex items-center gap-2 px-3 h-10 rounded-lg border border-[#DEE0E3] focus-within:border-[#00B96B] focus-within:ring-2 focus-within:ring-[#00B96B]/15 bg-white">
            <Lock class="w-4 h-4 text-[#8F959E] shrink-0" />
            <input
              v-model="password"
              type="password"
              maxlength="128"
              autocomplete="new-password"
              placeholder="至少 8 位"
              class="w-full text-[16px] sm:text-sm text-[#1F2329] focus:outline-none bg-transparent"
            />
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="block text-xs font-medium text-[#646A73]">确认密码</label>
          <div class="flex items-center gap-2 px-3 h-10 rounded-lg border border-[#DEE0E3] focus-within:border-[#00B96B] focus-within:ring-2 focus-within:ring-[#00B96B]/15 bg-white">
            <Lock class="w-4 h-4 text-[#8F959E] shrink-0" />
            <input
              v-model="confirmPassword"
              type="password"
              maxlength="128"
              autocomplete="new-password"
              placeholder="再次输入密码"
              class="w-full text-[16px] sm:text-sm text-[#1F2329] focus:outline-none bg-transparent"
            />
          </div>
        </div>

        <p v-if="errorMsg" class="text-xs text-[#F54A45] bg-[#FEECEB] px-3 py-2 rounded-lg">
          {{ errorMsg }}
        </p>

        <button
          type="submit"
          :disabled="loading"
          class="w-full h-10 rounded-lg bg-[#00B96B] hover:bg-[#009A58] disabled:opacity-60 text-white text-sm font-medium flex items-center justify-center gap-1.5 transition"
        >
          <span>{{ loading ? '正在创建账号...' : '创建并进入指挥台' }}</span>
          <ArrowRight class="w-4 h-4" />
        </button>
      </form>

      <button
        type="button"
        class="mx-auto flex items-center gap-1 text-xs text-[#646A73] hover:text-[#3370FF]"
        @click="emit('back')"
      >
        <ArrowLeft class="w-3.5 h-3.5" />返回登录
      </button>
    </div>
  </div>
</template>
