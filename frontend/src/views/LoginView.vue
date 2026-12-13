<script setup lang="ts">
import { ref } from 'vue'
import { Lock, User, ArrowRight } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'
import { ApiError } from '@/api/client'
import RegisterForm from '@/components/auth/RegisterForm.vue'

const auth = useAuthStore()
const inviteFromUrl = new URLSearchParams(window.location.search).get('invite')?.trim() || ''
const mode = ref<'login' | 'register'>(inviteFromUrl ? 'register' : 'login')
const username = ref('admin')
const password = ref('')
const loading = ref(false)
const errorMsg = ref('')

async function onSubmit() {
  if (!username.value.trim() || !password.value) {
    errorMsg.value = '请输入用户名和密码'
    return
  }
  loading.value = true
  errorMsg.value = ''
  try {
    await auth.login(username.value.trim(), password.value)
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '登录失败，请检查后端服务'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <RegisterForm
    v-if="mode === 'register'"
    :initial-code="inviteFromUrl"
    @back="mode = 'login'"
  />
  <div v-else class="min-h-screen bg-[#F5F6F7] flex items-center justify-center p-4">
    <div class="w-full max-w-[400px] bg-white rounded-2xl border border-[#DEE0E3] shadow-sm p-8 space-y-6">
      <div class="space-y-2 text-center">
        <div class="w-12 h-12 mx-auto rounded-xl bg-[#3370FF] text-white font-bold text-xl flex items-center justify-center shadow-sm">
          M
        </div>
        <h1 class="text-xl font-semibold text-[#1F2329]">Muse Hub</h1>
        <p class="text-xs text-[#8F959E]">登录主人账号，进入多智能体飞书风指挥台</p>
      </div>

      <form class="space-y-4" @submit.prevent="onSubmit">
        <div class="space-y-1.5">
          <label class="block text-xs font-medium text-[#646A73]">管理员账号</label>
          <div class="flex items-center gap-2 px-3 h-10 rounded-lg border border-[#DEE0E3] focus-within:border-[#3370FF] focus-within:ring-2 focus-within:ring-[#3370FF]/15 bg-white">
            <User class="w-4 h-4 text-[#8F959E] shrink-0" />
            <input
              v-model="username"
              type="text"
              autocomplete="username"
              placeholder="admin"
              class="w-full text-[16px] sm:text-sm text-[#1F2329] focus:outline-none bg-transparent"
            />
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="block text-xs font-medium text-[#646A73]">密码</label>
          <div class="flex items-center gap-2 px-3 h-10 rounded-lg border border-[#DEE0E3] focus-within:border-[#3370FF] focus-within:ring-2 focus-within:ring-[#3370FF]/15 bg-white">
            <Lock class="w-4 h-4 text-[#8F959E] shrink-0" />
            <input
              v-model="password"
              type="password"
              autocomplete="current-password"
              placeholder="请输入密码"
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
          class="w-full h-10 rounded-lg bg-[#3370FF] hover:bg-[#2860E1] disabled:opacity-60 text-white text-sm font-medium flex items-center justify-center gap-1.5 transition"
        >
          <span>{{ loading ? '正在验证...' : '登录指挥台' }}</span>
          <ArrowRight class="w-4 h-4" />
        </button>
      </form>

      <div class="text-center text-xs text-[#8F959E]">
        收到邀请？
        <button type="button" class="text-[#3370FF] hover:underline" @click="mode = 'register'">
          使用邀请码注册
        </button>
      </div>
    </div>
  </div>
</template>
